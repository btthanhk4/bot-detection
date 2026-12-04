"""
MongoDB Database Module for Bot Detection Results
===================================================
Provides persistent storage for detection sessions, replacing the in-memory
JSON file buffer. Uses pymongo with connection pooling and automatic reconnection.

Collections:
  - detection_results: All analyzed sessions with AI verdicts
  - telemetry_captures: Opt-in immutable snapshots with first model observation
  - touch_samples: Opt-in phone/tablet gestures with weak labels, for training
"""

import json
import logging
import math
import os
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from pymongo.errors import DuplicateKeyError

from api_service import clicks, geoip
from api_service.config import settings
from core_ml.features.mouse_features import (
    MAX_MOUSE_RECORDS,
    compute_statistical_features,
    records_to_chunks,
    sanitize_mouse_records,
)

logger = logging.getLogger("bot_detection.database")

# ── MongoDB Connection ──
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://silkmoon-mongodb:27017")
MONGO_DB = os.environ.get("MONGO_DB", "bot_detection")

_client = None
_db = None
_indexes_ready = False
_connect_lock = threading.Lock()
_retry_after = 0.0

BSON_INT64_MIN = -(2**63)
BSON_INT64_MAX = 2**63 - 1
EVENT_SEQUENCE_LIMIT = 999_999
EVENT_ORDER_SCALE = EVENT_SEQUENCE_LIMIT + 1
RETENTION_SECONDS = settings.DATA_RETENTION_DAYS * 86400


class DatabasePersistenceError(RuntimeError):
    """Raised when a database write fails rather than being intentionally rejected."""


class DatabaseIngestionPaused(RuntimeError):
    """Raised while an administrative delete temporarily blocks new writes."""

    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__("Telemetry ingestion is temporarily paused")


def _sanitize_bson_value(value, depth: int = 0):
    """Bound untrusted nested values to a BSON-safe, dashboard-safe subset."""
    # Six levels keep breakdown.automation_evidence.families[<family>][i] intact.
    if depth > 6:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return max(BSON_INT64_MIN, min(BSON_INT64_MAX, value))
    if isinstance(value, float):
        return max(-1e12, min(1e12, value)) if math.isfinite(value) else 0.0
    if isinstance(value, str):
        return value[:4096]
    if isinstance(value, dict):
        sanitized = {}
        for raw_key, item in list(value.items())[:100]:
            key = str(raw_key)[:128].replace(".", "_")
            if key.startswith("$"):
                key = "_" + key[1:]
            sanitized[key] = _sanitize_bson_value(item, depth + 1)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [_sanitize_bson_value(item, depth + 1) for item in value[:100]]
    return str(value)[:4096]


def _safe_probability(value, default: float = 0.0) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        numeric = default
    if not math.isfinite(numeric):
        numeric = default
    return round(max(0.0, min(1.0, numeric)), 4)

def get_db():
    """Lazy-initialize MongoDB connection with retry logic."""
    global _client, _db, _indexes_ready, _retry_after
    if _db is not None:
        return _db
    if time.monotonic() < _retry_after:
        return None
    with _connect_lock:
        if _db is not None:
            return _db
        if time.monotonic() < _retry_after:
            return None
        try:
            from pymongo import MongoClient
            _client = MongoClient(
                MONGO_URI,
                serverSelectionTimeoutMS=1500,
                connectTimeoutMS=1500,
                maxPoolSize=10,
                tz_aware=True,
            )
            _client.admin.command("ping")
            _db = _client[MONGO_DB]
            _indexes_ready = _ensure_indexes(_db)
            logger.info(f"[DB] Connected to MongoDB database: {MONGO_DB}")
            return _db
        except Exception as e:
            logger.error(f"[DB] MongoDB connection failed: {e}")
            if _client is not None:
                _client.close()
            _client = None
            _db = None
            _indexes_ready = False
            _retry_after = time.monotonic() + 10.0
            return None


def close_database():
    """Close the current client and reset cached connection state."""
    global _client, _db, _indexes_ready, _retry_after
    with _connect_lock:
        client = _client
        _client = None
        _db = None
        _indexes_ready = False
        _retry_after = 0.0
    if client is not None:
        try:
            client.close()
        except Exception:
            logger.exception("[DB] Failed to close MongoDB client cleanly")


def is_database_ready() -> bool:
    """Ping MongoDB so readiness detects a stale or disconnected client."""
    global _client, _db, _indexes_ready, _retry_after
    db = get_db()
    client = _client
    if db is None or client is None:
        return False
    try:
        client.admin.command("ping")
        if not _indexes_ready:
            with _connect_lock:
                if _db is db:
                    _indexes_ready = _ensure_indexes(db)
        return _indexes_ready
    except Exception as exc:
        logger.warning(f"[DB] MongoDB readiness ping failed: {exc}")
        with _connect_lock:
            # A concurrent reconnect may already have installed a healthy client.
            if _client is client:
                _client = None
                _db = None
                _indexes_ready = False
                _retry_after = time.monotonic() + 1.0
                try:
                    client.close()
                except Exception:
                    pass
        return False


def _ensure_indexes(db):
    """Create indexes for efficient queries."""
    all_ready = True
    indexes = [
        (db["detection_results"], "sessionId_1", [("sessionId", 1)], {"unique": True}),
        (db["detection_results"], "verdict_1", [("verdict", 1)], {}),
        (db["detection_results"], "visitorId_1", [("visitorId", 1)], {}),
        (
            db["detection_results"],
            "created_at_1_verdict_1",
            [("created_at", 1), ("verdict", 1)],
            {},
        ),
        (db["detection_results"], "updated_at_-1", [("updated_at", -1)], {"expireAfterSeconds": RETENTION_SECONDS}),
        # The traffic table's verdict filter reads session ids from this index alone; without it
        # every dashboard poll scanned the whole collection (10 KB a session, with the path) and
        # pushed MongoDB over its memory limit (2026-11-10).
        (db["detection_results"], "table_verdict",
         [("verdict", 1), ("decision_state", 1), ("breakdown.decision_deferred", 1), ("sessionId", 1)], {}),
        # An ad network asks for the verdict of one click (api_service.clicks).
        (db["detection_results"], "click_id_1", [("click_id", 1)], {"sparse": True}),
        # The monitoring views filter by the visitor's country (one page runs ads in many).
        # Both orders: a website's countries, and one country's sessions across websites (the
        # traffic table reads its session ids from this index alone).
        (db["detection_results"], "site_id_1_country_code_1", [("site_id", 1), ("country_code", 1)], {}),
        (db["detection_results"], "country_code_1_sessionId_1", [("country_code", 1), ("sessionId", 1)], {}),
        (db["deleted_sessions"], "expires_at_1", [("expires_at", 1)], {"expireAfterSeconds": 0}),
        (db["telemetry_captures"], "expires_at_1", [("expires_at", 1)], {"expireAfterSeconds": 0}),
        (db["telemetry_captures"], "sessionId_1_received_at_1", [("sessionId", 1), ("received_at", 1)], {}),
        (db["telemetry_captures"], "study_site_received_event",
         [("study_id", 1), ("site_id", 1), ("received_at", 1), ("event_id", 1)], {}),
    ]
    for collection, name, keys, options in indexes:
        try:
            existing = collection.index_information().get(name)
            existing_keys = [tuple(item) for item in (existing or {}).get("key", [])]
            managed_defaults = {
                "unique": False,
                "sparse": False,
                "expireAfterSeconds": None,
                "partialFilterExpression": None,
            }
            options_match = bool(existing) and all(
                existing.get(key, default) == options.get(key, default)
                for key, default in managed_defaults.items()
            )

            if existing and (existing_keys != keys or not options_match):
                logger.info(f"[DB] Rebuilding index {name} with updated options")
                previous_options = {
                    key: existing[key]
                    for key in ("unique", "sparse", "expireAfterSeconds", "partialFilterExpression")
                    if key in existing
                }
                collection.drop_index(name)
                try:
                    collection.create_index(keys, name=name, **options)
                except Exception:
                    # Preserve the old protection if the migration cannot be
                    # applied (for example, duplicate values block uniqueness).
                    try:
                        collection.create_index(existing_keys, name=name, **previous_options)
                    except Exception as restore_error:
                        logger.error(f"[DB] Failed to restore index {name}: {restore_error}")
                    raise
                existing = collection.index_information().get(name)

            if not existing:
                collection.create_index(keys, name=name, **options)
        except Exception as e:
            all_ready = False
            logger.warning(f"[DB] Index creation warning for {name}: {e}")

    # Older releases expired active sessions from their creation time. Keep
    # that protection until the replacement updated_at TTL index is ready,
    # then remove it so active sessions retain a full retention window.
    if all_ready:
        try:
            detections = db["detection_results"]
            if "created_at_-1" in detections.index_information():
                # TTL indexes ignore documents without their indexed date.
                # Backfill legacy rows before removing the old protection.
                detections.update_many(
                    {
                        "$or": [
                            {"updated_at": {"$exists": False}},
                            {"updated_at": None},
                        ],
                        "created_at": {"$type": "date"},
                    },
                    [{"$set": {"updated_at": "$created_at"}}],
                )
                detections.drop_index("created_at_-1")
        except Exception as e:
            all_ready = False
            logger.warning(f"[DB] Obsolete index cleanup warning for created_at_-1: {e}")
    if all_ready:
        clicks.backfill_in_background(db)
        geoip.backfill_countries_in_background(db)
    return all_ready


# Fields refreshed when a later page may not replace the session's verdict.
_ACTIVITY_FIELDS = ("visitorId", "pageUrl", "client_ip", "event_order", "event_timestamp", "event_sequence", "updated_at",
                    "last_action", "page_view_id")


def is_session_closed(session_id: str) -> bool:
    """True while an admin delete tombstones this session id (writes are refused)."""
    db = get_db()
    if db is None or not session_id:
        return False
    try:
        return db["deleted_sessions"].find_one(
            {"sessionId": str(session_id), "expires_at": {"$gt": datetime.now(timezone.utc)}}, {"_id": 1}
        ) is not None
    except Exception:
        return False


def _writes_are_blocked(db, session_id: str) -> bool:
    now = datetime.now(timezone.utc)
    control = db["service_control"].find_one({"_id": "ingestion"}, {"blocked_until": 1})
    if control and control.get("blocked_until") and control["blocked_until"] > now:
        remaining = math.ceil((control["blocked_until"] - now).total_seconds())
        raise DatabaseIngestionPaused(max(1, remaining))
    return db["deleted_sessions"].find_one(
        {"sessionId": session_id, "expires_at": {"$gt": now}}, {"_id": 1}
    ) is not None


def save_telemetry_capture(snapshot: dict, analysis: Optional[dict] = None) -> Optional[str]:
    """Insert a raw snapshot once; attach only its first successful prediction.

    A retry never changes raw data, capture provenance, or the retention clock.
    None means an expired/tombstoned event, not an unavailable database.
    """
    db = get_db()
    if db is None or (db is _db and not _indexes_ready):
        raise DatabasePersistenceError("Research capture database is unavailable")
    try:
        session_id = snapshot["sessionId"]
        expires_at = datetime.fromtimestamp(snapshot["expires_at_ms"] / 1000, timezone.utc)
        if expires_at <= datetime.now(timezone.utc) or _writes_are_blocked(db, session_id):
            return None
        collection = db["telemetry_captures"]
        identifier = snapshot["event_id"]
        doc = {**snapshot, "_id": identifier, "expires_at": expires_at}
        try:
            collection.update_one({"_id": identifier}, {"$setOnInsert": doc}, upsert=True)
        except DuplicateKeyError:
            # Concurrent identical inserts are successful idempotent retries.
            if collection.find_one({"_id": identifier}, {"_id": 1}) is None:
                raise
        if analysis is not None:
            analysis_json = json.dumps(analysis, ensure_ascii=True, allow_nan=False)
            collection.update_one(
                {"_id": identifier, "analysis_json": {"$exists": False}},
                {"$set": {"analysis_json": analysis_json}},
            )
        try:
            blocked = _writes_are_blocked(db, session_id)
        except DatabaseIngestionPaused:
            collection.delete_many({"sessionId": session_id})
            raise
        if blocked:
            collection.delete_many({"sessionId": session_id})
            return None
        return identifier
    except DatabaseIngestionPaused:
        raise
    except Exception as exc:
        logger.exception("[DB] Research capture write failed")
        raise DatabasePersistenceError("Failed to persist research capture") from exc


# Heartbeats resend the same gestures; skip a write when its label is unchanged.
_touch_written = OrderedDict()
_touch_written_lock = threading.Lock()
_TOUCH_WRITTEN_MAX = 20_000
_touch_indexes_ready = False


def _ensure_touch_indexes(db) -> bool:
    """Separate from the detection indexes: training data must not gate detection."""
    global _touch_indexes_ready
    if _touch_indexes_ready:
        return True
    try:
        collection = db["touch_samples"]
        collection.create_index([("expires_at", 1)], name="expires_at_1", expireAfterSeconds=0)
        collection.create_index([("sessionId", 1)], name="sessionId_1")
        collection.create_index([("label_hint", 1), ("device", 1)], name="label_hint_1_device_1")
        _touch_indexes_ready = True
    except Exception as e:
        logger.warning(f"[DB] Touch sample indexes unavailable: {e}")
    return _touch_indexes_ready


def save_touch_samples(samples: List[dict]) -> int:
    """Upsert gesture samples: raw geometry once, the latest weak label each time it changes."""
    db = get_db()
    # Without the TTL index samples would never expire: store nothing.
    if db is None or not samples or not _ensure_touch_indexes(db):
        return 0
    session_id = samples[0]["sessionId"]
    if _writes_are_blocked(db, session_id):
        return 0
    now = datetime.now(timezone.utc)
    collection = db["touch_samples"]
    written = 0
    for sample in samples:
        label_key = (sample["label_hint"], sample["verdict"])
        with _touch_written_lock:
            if _touch_written.get(sample["_id"]) == label_key:
                continue
        raw = {key: value for key, value in sample.items()
               if key not in {"label_hint", "verdict", "automation_rule", "touch_flags", "policy_version"}}
        collection.update_one(
            {"_id": sample["_id"]},
            {
                "$setOnInsert": {
                    **raw, "created_at": now,
                    "expires_at": now + timedelta(days=settings.TOUCH_RETENTION_DAYS),
                },
                "$set": {
                    "label_hint": sample["label_hint"], "verdict": sample["verdict"],
                    "automation_rule": sample["automation_rule"], "touch_flags": sample["touch_flags"],
                    "policy_version": sample["policy_version"], "updated_at": now,
                },
            },
            upsert=True,
        )
        written += 1
        with _touch_written_lock:
            _touch_written[sample["_id"]] = label_key
            _touch_written.move_to_end(sample["_id"])
            while len(_touch_written) > _TOUCH_WRITTEN_MAX:
                _touch_written.popitem(last=False)
    return written


def get_touch_sample_stats() -> Optional[dict]:
    db = get_db()
    if db is None:
        return None
    try:
        rows = db["touch_samples"].aggregate([
            {"$group": {"_id": {"label": "$label_hint", "device": "$device", "kind": "$features.kind"},
                        "count": {"$sum": 1}, "sessions": {"$addToSet": "$sessionId"}}},
        ])
        return {"groups": [
            {**row["_id"], "count": row["count"], "sessions": len(row["sessions"])} for row in rows
        ]}
    except Exception as e:
        logger.error(f"[DB] Touch sample stats failed: {e}")
        return None


def export_touch_samples(after: Optional[str] = None, label: Optional[str] = None, limit: int = 500) -> Optional[dict]:
    """A page of samples ordered by id; pass the returned ``next`` as ``after``."""
    db = get_db()
    if db is None:
        return None
    query = {}
    if after:
        query["_id"] = {"$gt": after}
    if label:
        query["label_hint"] = label
    try:
        docs = list(db["touch_samples"].find(query).sort("_id", 1).limit(limit))
        for doc in docs:
            for key in ("created_at", "updated_at", "expires_at"):
                if isinstance(doc.get(key), datetime):
                    doc[key] = doc[key].isoformat()
        return {"samples": docs, "next": docs[-1]["_id"] if len(docs) == limit else None}
    except Exception as e:
        logger.error(f"[DB] Touch sample export failed: {e}")
        return None


def delete_touch_samples() -> Optional[int]:
    db = get_db()
    if db is None:
        return None
    try:
        with _touch_written_lock:
            _touch_written.clear()
        return db["touch_samples"].delete_many({}).deleted_count
    except Exception as e:
        logger.error(f"[DB] Touch sample delete failed: {e}")
        return None


def save_detection_result(telemetry: dict, analysis: dict) -> Optional[str]:
    """
    Save a detection result to MongoDB.
    Uses upsert on sessionId to update existing sessions (multiple heartbeats).
    Skips if sessionId was recently deleted (blacklisted).
    Returns the inserted/updated document ID, or None when the write is
    intentionally rejected. Raises DatabasePersistenceError when persistence
    is unavailable or an attempted write fails.
    """
    db = get_db()
    if db is None:
        raise DatabasePersistenceError("Database is unavailable")
    # Real connections must not accept writes until required uniqueness/TTL
    # guarantees are installed. Test doubles are intentionally unaffected.
    if db is _db and not _indexes_ready:
        raise DatabasePersistenceError("Required database indexes are unavailable")

    try:
        session_id = str(telemetry.get("sessionId") or f"unknown_{uuid.uuid4().hex}")[:128]

        if _writes_are_blocked(db, session_id):
            return None

        mouse_data = telemetry.get("mouse")
        mouse_data = mouse_data if isinstance(mouse_data, dict) else {}
        records = mouse_data.get("records") or mouse_data.get("trajectory") or []
        records = records if isinstance(records, list) else []
        sanitized_records = sanitize_mouse_records(records, max_records=MAX_MOUSE_RECORDS)
        inference_records = sanitize_mouse_records(
            [
                record for record in records
                if isinstance(record, dict) and record.get("source") != "touch"
            ],
            max_records=MAX_MOUSE_RECORDS,
        )
        mouse_stats = compute_statistical_features(inference_records)
        mouse_stats["chunks_count"] = len(records_to_chunks(inference_records))
        mouse_stats["has_enough_data"] = mouse_stats["chunks_count"] > 0
        captured_count = len(sanitized_records)
        now = datetime.now(timezone.utc)
        raw_sequence = telemetry.get("sequence")
        raw_timestamp = telemetry.get("timestamp")
        raw_received_at = telemetry.get("received_at")
        if raw_timestamp is None:
            raw_timestamp = raw_received_at
        normalized_event_timestamp = None
        try:
            sequence = max(0, min(int(raw_sequence or 0), EVENT_SEQUENCE_LIMIT))
        except (TypeError, ValueError, OverflowError):
            sequence = 0
        try:
            if raw_timestamp is not None:
                # Millisecond timestamp is the lifecycle-safe primary order; sequence
                # only breaks ties. This allows a reused custom sessionId after reload.
                timestamp = max(0, min(int(raw_timestamp), 9_000_000_000_000))
                if raw_received_at is not None:
                    received_at = max(0, min(int(raw_received_at), 9_000_000_000_000))
                    timestamp = max(received_at - 86_400_000, min(timestamp, received_at + 300_000))
                normalized_event_timestamp = timestamp
                event_order = timestamp * EVENT_ORDER_SCALE + sequence
            else:
                # Backward compatibility for callers that only provide sequence.
                event_order = max(0, min(int(raw_sequence), 9007199254740991))
        except (TypeError, ValueError, OverflowError):
            normalized_event_timestamp = int(now.timestamp() * 1000)
            event_order = normalized_event_timestamp * EVENT_ORDER_SCALE + sequence

        verdict = str(analysis.get("verdict") or "UNKNOWN")[:32].upper()
        if verdict not in {"HUMAN", "BOT", "SUSPECT"}:
            verdict = "UNKNOWN"
        # Policy 24: a rule-based BOT locks the session at once; a BOT from the mouse models
        # locks on its second snapshot. One odd window (Balabit: 1 of 1,676 people, an RDP
        # recording at 9 Hz) is then replaced by the next verdict instead of sticking.
        rule_locked = bool((analysis.get("breakdown") or {}).get("verdict_locked", verdict == "BOT"))
        previous = db["detection_results"].find_one({"sessionId": session_id}, {"bot_strikes": 1}) or {}
        bot_strikes = int(previous.get("bot_strikes") or 0) + (1 if verdict == "BOT" and not rule_locked else 0)
        doc = {
            "sessionId": session_id,
            "visitorId": telemetry.get("visitorId"),
            **({"device_token": telemetry["deviceToken"]} if telemetry.get("deviceToken") else {}),
            "client_ip": telemetry.get("client_ip"),
            "pageUrl": telemetry.get("pageUrl"),
            "referrer": telemetry.get("referrer"),
            # "pagehide" means the tab was closed or left: the visitor is no longer online.
            "last_action": str(telemetry.get("action") or "telemetry")[:32],
            "verdict": verdict,
            "bot_probability": _safe_probability(analysis.get("bot_probability")),
            "decision_state": str(analysis.get("decision_state") or "FINAL")[:32],
            "score_calibrated": analysis.get("score_calibrated") is True,
            "policy_version": str(analysis.get("policy_version") or "")[:32],
            "is_bot": verdict == "BOT",
            "verdict_locked": rule_locked or (verdict == "BOT" and bot_strikes >= 2),
            "bot_strikes": bot_strikes,
            "confidence": _safe_probability(analysis.get("confidence")),
            "model_bundle_id": str(analysis.get("model_bundle_id") or "")[:128],
            "breakdown": _sanitize_bson_value(analysis.get("breakdown", {})),
            "reasons": _sanitize_bson_value(analysis.get("reasons", [])),
            "mouse_points_captured": captured_count,
            # Preserve detail data without allowing malformed nested values to
            # make the whole BSON write fail.
            "fingerprint": _sanitize_bson_value(telemetry.get("fingerprint") or {}),
            "botd": _sanitize_bson_value(telemetry.get("botd") or {}),
            "mouse_stats": mouse_stats,
            "mouse_trajectory": sanitized_records[-200:],
            "event_order": event_order,
            "event_timestamp": normalized_event_timestamp,
            "event_sequence": sequence,
            "updated_at": now,
            "page_view_id": telemetry.get("_page_view_id"),
            # Policy 48: a verdict mapped from too little evidence (core_ml.three_verdicts).
            "verdict_mapped": bool((analysis.get("breakdown") or {}).get("three_verdicts")),
            # DATACAT-ML shadow score (core_ml.ml_shadow): recorded for comparison only, never the verdict.
            **({"ml_shadow": _sanitize_bson_value(analysis["ml_shadow"])}
               if isinstance(analysis.get("ml_shadow"), dict) else {}),
        }
        # The website of the landing page: from the Origin the browser sent (the page URL picks
        # among sites sharing a domain), or unverified from a matching Referer and page. Written
        # once, so a visitor who follows a link to another page stays with the page that brought
        # them, and a later event never erases the attribution.
        site_fields = {}
        if telemetry.get("_site_id"):
            site_fields = {"site_id": str(telemetry["_site_id"])[:64],
                           "site_unverified": bool(telemetry.get("_site_unverified"))}

        visitor_id = telemetry.get("visitorId")
        if normalized_event_timestamp is None:
            event_order_filter = {
                "$or": [{"event_order": {"$lte": event_order}}, {"event_order": {"$exists": False}}]
            }
        else:
            # Compare timestamp and sequence independently so changing the packed
            # event_order scale remains compatible with documents from older releases.
            event_order_filter = {
                "$or": [
                    {"event_timestamp": {"$lt": normalized_event_timestamp}},
                    {
                        "event_timestamp": normalized_event_timestamp,
                        "event_sequence": {"$lte": sequence},
                    },
                    {
                        # MongoDB's null match also covers documents where this
                        # field is absent, preserving sequence-only legacy rows.
                        "event_timestamp": None,
                        "event_order": {"$lte": event_order},
                    },
                ]
            }
        # A session spans every page of a tab. A later page may not erase a firm
        # decision: a short page without enough evidence keeps the earlier FINAL
        # verdict, and a locked FINAL BOT stays BOT (release gates count "ever
        # BOT"). Only verdicts marked unlocked (idle cloud browser) may be overturned.
        # Policy 48: a verdict mapped from too little evidence replaces another mapped one (a desktop page that
        # stays idle turns SUSPECT) or an old insufficient one, never one the evidence made: an untouched later
        # page does not erase what an earlier page showed.
        sticky_filter = (
            {"decision_state": {"$ne": "FINAL"}}
            if doc["decision_state"] != "FINAL"
            else {"$or": [{"decision_state": {"$ne": "FINAL"}}, {"verdict_mapped": True}]}
            if doc["verdict_mapped"]
            else {"$or": [{"is_bot": {"$ne": True}}, {"decision_state": {"$ne": "FINAL"}},
                          {"verdict_locked": False}]}
            if verdict != "BOT"
            else {}
        )
        # The browser that started the session owns it. Its visitorId is a hash of the user agent, screen,
        # canvas and more, and one of them can change mid-session: Chrome's "desktop site" switches the user
        # agent (a Samsung test, 18 Nov 2026: 11 snapshots with 46 touches never reached the verdict), a WebGL
        # context can come back empty. The same browser still carries the random deviceToken of its
        # localStorage; another device sharing a custom sessionId carries another one and stays rejected.
        owner = [{"visitorId": visitor_id}, {"visitorId": None}]
        if telemetry.get("deviceToken"):
            owner.append({"device_token": telemetry["deviceToken"]})
        base_conditions = [
            event_order_filter,
            {"$or": owner},
        ]
        update_filter = {"sessionId": session_id, "$and": [*base_conditions, sticky_filter]}
        collection = db["detection_results"]
        result = collection.update_one(update_filter, {"$set": doc}, upsert=False)
        if result.matched_count == 0 and sticky_filter:
            # The earlier verdict stands; still record that the session is active.
            result = collection.update_one(
                {"sessionId": session_id, "$and": base_conditions},
                {"$set": {key: doc[key] for key in _ACTIVITY_FIELDS if key in doc}},
                upsert=False,
            )
        if result.matched_count == 0:
            insert_doc = {**doc, **site_fields, **clicks.click_params(doc["pageUrl"], telemetry.get("_site_id")),
                          "landing_url": doc["pageUrl"], "created_at": now,
                          # The country of the address the session started from.
                          "country_code": geoip.country_of(doc.get("client_ip"))}
            try:
                collection.insert_one(insert_doc)
            except DuplicateKeyError:
                # A concurrent first heartbeat may have inserted the session. Retry
                # the conditional update; a stale or foreign visitor stays rejected.
                result = collection.update_one(update_filter, {"$set": doc}, upsert=False)
                if result.matched_count == 0:
                    return None
        # The ad click that brought the visitor (the first page that names one).
        clicks.record(collection, session_id, doc["pageUrl"], telemetry.get("_site_id"))
        if site_fields:
            collection.update_one({"sessionId": session_id, "site_id": None}, {"$set": site_fields})
            if not site_fields["site_unverified"]:
                collection.update_one({"sessionId": session_id, **site_fields, "site_unverified": True},
                                      {"$set": {"site_unverified": False}})

        # Close the delete/write race: a tombstone created during this write wins.
        try:
            blocked_after_write = _writes_are_blocked(db, session_id)
        except DatabaseIngestionPaused:
            collection.delete_one({"sessionId": session_id})
            raise
        if blocked_after_write:
            collection.delete_one({"sessionId": session_id})
            return None
        return session_id
    except DatabaseIngestionPaused:
        raise
    except Exception as e:
        logger.error(f"[DB] Save failed: {e}")
        raise DatabasePersistenceError("Failed to persist detection result") from e


def get_recent_results(limit: int = 50, site_filter: Optional[dict] = None) -> Optional[List[dict]]:
    """Get most recent detection results, sorted by created_at descending."""
    db = get_db()
    if db is None:
        return None

    try:
        cursor = db["detection_results"].find(
            site_filter or {},
            {
                "_id": 0,
                "sessionId": 1,
                "visitorId": 1,
                "client_ip": 1,
                "pageUrl": 1,
                "site_id": 1,
                "site_unverified": 1,
                "landing_url": 1,
                "verdict": 1,
                "bot_probability": 1,
                "decision_state": 1,
                "score_calibrated": 1,
                "policy_version": 1,
                "is_bot": 1,
                "confidence": 1,
                "model_bundle_id": 1,
                "breakdown": 1,
                "reasons": 1,
                "mouse_points_captured": 1,
                "fingerprint": 1,
                "botd": 1,
                "mouse_stats": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        ).sort("updated_at", -1).limit(max(1, min(int(limit), 200)))
        results = []
        for doc in cursor:
            # Convert datetime to epoch ms for frontend compatibility
            created_at = doc.get("created_at")
            updated_at = doc.get("updated_at")
            effective_time = updated_at or created_at
            if effective_time and hasattr(effective_time, "timestamp"):
                doc["received_at"] = int(effective_time.timestamp() * 1000)
            if created_at and hasattr(created_at, "timestamp"):
                doc["created_at"] = int(created_at.timestamp() * 1000)
            if updated_at and hasattr(updated_at, "timestamp"):
                doc["updated_at"] = int(updated_at.timestamp() * 1000)
            results.append(_sanitize_bson_value(doc))
        return results
    except Exception as e:
        logger.error(f"[DB] Query failed: {e}")
        return None


def get_traffic_timeline(
    window_minutes: int = 60,
    bucket_minutes: int = 1,
    now: Optional[datetime] = None,
    utc_offset_minutes: int = 0,
    site_filter: Optional[dict] = None,
) -> Optional[dict]:
    """Aggregate newly-created sessions into fixed time buckets.

    Buckets are aligned to the viewer's UTC offset, so a day bucket runs from
    local midnight to midnight.
    """
    db = get_db()
    if db is None:
        return None

    try:
        window_minutes = max(1, min(int(window_minutes), 43200))
        bucket_minutes = max(1, min(int(bucket_minutes), 1440))
        bucket_count = max(1, math.ceil(window_minutes / bucket_minutes))
        bucket_ms = bucket_minutes * 60_000
        offset_ms = max(-720, min(int(utc_offset_minutes), 840)) * 60_000

        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        now_ms = int(current_time.timestamp() * 1000)
        window_end_ms = (((now_ms + offset_ms) // bucket_ms) + 1) * bucket_ms - offset_ms
        window_start_ms = window_end_ms - bucket_count * bucket_ms
        window_start = datetime.fromtimestamp(window_start_ms / 1000, timezone.utc)
        window_end = datetime.fromtimestamp(window_end_ms / 1000, timezone.utc)

        # created_at is server-generated when a session first appears, so an
        # active session is counted once instead of moving between buckets on
        # every heartbeat. updated_at is only a compatibility fallback.
        in_window = {
            "$or": [
                {"created_at": {"$gte": window_start, "$lt": window_end}},
                {
                    "created_at": None,
                    "updated_at": {"$gte": window_start, "$lt": window_end},
                },
            ]
        }
        pipeline = [
            {"$match": {"$and": [site_filter, in_window]} if site_filter else in_window},
            {
                "$project": {
                    "event_time": {"$ifNull": ["$created_at", "$updated_at"]},
                    "verdict": {"$toUpper": {"$ifNull": ["$verdict", "SUSPECT"]}},
                    "deferred": {"$eq": ["$decision_state", "INSUFFICIENT_EVIDENCE"]},
                }
            },
            {
                "$project": {
                    "bucket_start": {
                        "$subtract": [
                            {"$toLong": "$event_time"},
                            {"$mod": [{"$add": [{"$toLong": "$event_time"}, offset_ms]}, bucket_ms]},
                        ]
                    },
                    "verdict": 1,
                    "deferred": 1,
                }
            },
            {
                "$group": {
                    "_id": "$bucket_start",
                    "total": {"$sum": 1},
                    "human": {
                        "$sum": {"$cond": [{"$eq": ["$verdict", "HUMAN"]}, 1, 0]}
                    },
                    "bot": {
                        "$sum": {"$cond": [{"$eq": ["$verdict", "BOT"]}, 1, 0]}
                    },
                    # Sessions still short of data are their own series, as on the cards.
                    "insufficient": {
                        "$sum": {"$cond": [{"$and": [
                            "$deferred", {"$not": [{"$in": ["$verdict", ["HUMAN", "BOT"]]}]},
                        ]}, 1, 0]}
                    },
                }
            },
            {"$sort": {"_id": 1}},
        ]

        counts = {}
        for row in db["detection_results"].aggregate(pipeline, allowDiskUse=False):
            bucket_start = int(row.get("_id", 0))
            if bucket_start < window_start_ms or bucket_start >= window_end_ms:
                continue
            total = max(0, int(row.get("total", 0)))
            human = max(0, int(row.get("human", 0)))
            bot = max(0, int(row.get("bot", 0)))
            insufficient = min(max(0, int(row.get("insufficient", 0))), max(0, total - human - bot))
            suspect = max(0, total - human - bot - insufficient)
            counts[bucket_start] = {
                "human": human,
                "suspect": suspect,
                "insufficient": insufficient,
                "bot": bot,
                "total": total,
            }

        buckets = []
        for index in range(bucket_count):
            bucket_start = window_start_ms + index * bucket_ms
            values = counts.get(
                bucket_start,
                {"human": 0, "suspect": 0, "insufficient": 0, "bot": 0, "total": 0},
            )
            buckets.append({"start": bucket_start, **values})

        return {
            "window_start": window_start_ms,
            "window_end": window_end_ms,
            "window_minutes": window_minutes,
            "bucket_minutes": bucket_minutes,
            "utc_offset_minutes": offset_ms // 60_000,
            "buckets": buckets,
        }
    except Exception as e:
        logger.error(f"[DB] Traffic timeline query failed: {e}")
        return None


def get_total_count(site_filter: Optional[dict] = None) -> Optional[int]:
    """Get total number of detection results."""
    db = get_db()
    if db is None:
        return None
    try:
        return db["detection_results"].count_documents(site_filter or {})
    except Exception as e:
        logger.error(f"[DB] Count failed: {e}")
        return None


def _forget_session_mouse(db, query: dict) -> None:
    """A deleted session's mouse-model scores (policy 40) and trajectory signatures (policy 41) go too;
    both expire on their own anyway. ``query`` selects by ``_id`` (the session id)."""
    try:
        db["session_mouse"].delete_many(query)
        db["trajectory_signatures"].delete_many({"s": query["_id"]} if "_id" in query else {})
    except Exception as e:
        logger.warning(f"[DB] Session mouse evidence could not be deleted: {e}")


def delete_session(session_id: str) -> Optional[bool]:
    """Delete a specific session by sessionId and blacklist it."""
    db = get_db()
    if db is None:
        return None
    try:
        now = datetime.now(timezone.utc)
        db["deleted_sessions"].update_one(
            {"sessionId": session_id},
            {"$set": {"expires_at": now + timedelta(minutes=10)}},
            upsert=True,
        )
        result = db["detection_results"].delete_one({"sessionId": session_id})
        captures = db["telemetry_captures"].delete_many({"sessionId": session_id})
        touches = db["touch_samples"].delete_many({"sessionId": session_id})
        _forget_session_mouse(db, {"_id": session_id})
        with _touch_written_lock:
            _touch_written.clear()
        return result.deleted_count > 0 or captures.deleted_count > 0 or touches.deleted_count > 0
    except Exception as e:
        logger.error(f"[DB] Delete failed: {e}")
        return None


def delete_site_sessions(site_filter: dict) -> Optional[List[str]]:
    """Delete every session of one website (``site_filter`` as ``sites.site_filter`` builds it),
    tombstoned like a single deletion so their open tabs start new sessions. Returns their ids."""
    db = get_db()
    if db is None:
        return None
    try:
        ids = {sid for sid in db["detection_results"].distinct("sessionId", site_filter) if sid}
        ids |= {doc["sessionId"] for doc in db["research_sessions"].find(
            {"attributed_site_id": site_filter.get("site_id"), "deleted": {"$ne": True}}, {"sessionId": 1})
            if doc.get("sessionId")}
        ids = sorted(ids)
        expires = datetime.now(timezone.utc) + timedelta(minutes=10)
        for start in range(0, len(ids), 1000):
            chunk = ids[start:start + 1000]
            db["deleted_sessions"].delete_many({"sessionId": {"$in": chunk}})
            db["deleted_sessions"].insert_many([{"sessionId": sid, "expires_at": expires} for sid in chunk])
            db["detection_results"].delete_many({"sessionId": {"$in": chunk}})
            db["telemetry_captures"].delete_many({"sessionId": {"$in": chunk}})
            db["touch_samples"].delete_many({"sessionId": {"$in": chunk}})
            _forget_session_mouse(db, {"_id": {"$in": chunk}})
        with _touch_written_lock:
            _touch_written.clear()
        return ids
    except Exception as e:
        logger.error(f"[DB] Delete of a site's sessions failed: {e}")
        return None


def delete_all_sessions() -> Optional[int]:
    """Delete all detection results. Returns number of deleted documents."""
    db = get_db()
    if db is None:
        return None
    try:
        now = datetime.now(timezone.utc)
        db["service_control"].update_one(
            {"_id": "ingestion"},
            # Fail closed for up to one hour if this process dies mid-delete.
            {"$set": {"blocked_until": now + timedelta(hours=1)}},
            upsert=True,
        )
        db["deleted_sessions"].delete_many({})
        result = db["detection_results"].delete_many({})
        db["telemetry_captures"].delete_many({})
        _forget_session_mouse(db, {})
        db["service_control"].update_one(
            {"_id": "ingestion"},
            # Give the API process time to clear its replay buffer before
            # accepting new writes.
            {"$set": {"blocked_until": datetime.now(timezone.utc) + timedelta(seconds=5)}},
            upsert=True,
        )
        return result.deleted_count
    except Exception as e:
        logger.error(f"[DB] Delete all failed: {e}")
        return None


def get_live_sessions(since: datetime, limit: int = 20000,
                      site_filter: Optional[dict] = None) -> Optional[List[dict]]:
    """Sessions active since a time, newest first, with what the Live View needs."""
    db = get_db()
    if db is None:
        return None
    try:
        return list(db["detection_results"].find(
            {"updated_at": {"$gte": since}, **(site_filter or {})},
            {"_id": 0, "sessionId": 1, "client_ip": 1, "verdict": 1, "decision_state": 1, "updated_at": 1,
             "last_action": 1},
        ).sort("updated_at", -1).limit(limit))
    except Exception as e:
        logger.error(f"[DB] Live session query failed: {e}")
        return None


def get_online_sessions(since: datetime, limit: int = 5000,
                        site_filter: Optional[dict] = None) -> Optional[List[dict]]:
    """Sessions that sent telemetry since a time and have not left the page."""
    db = get_db()
    if db is None:
        return None
    try:
        return list(db["detection_results"].find(
            # Left the page: closed ("pagehide") or hidden (collector 1.18), as live.LEFT_ACTIONS.
            {"updated_at": {"$gte": since}, "last_action": {"$nin": ["pagehide", "hidden"]}, **(site_filter or {})},
            {"_id": 0, "client_ip": 1, "verdict": 1, "decision_state": 1, "updated_at": 1, "last_action": 1},
        ).limit(limit))
    except Exception as e:
        logger.error(f"[DB] Online session query failed: {e}")
        return None


def get_summary_stats(site_filter: Optional[dict] = None) -> Optional[dict]:
    """Get aggregated statistics from the database."""
    db = get_db()
    if db is None:
        return None
    try:
        pipeline = [
            *([{"$match": site_filter}] if site_filter else []),
            {
                "$group": {
                    "_id": "$verdict",
                    "count": {"$sum": 1},
                    "avg_probability": {"$avg": "$bot_probability"},
                    # Deferred sessions (too little input to score) are shown apart
                    # from real suspicion; they stay inside the SUSPECT count.
                    "insufficient": {"$sum": {"$cond": [
                        {"$eq": ["$decision_state", "INSUFFICIENT_EVIDENCE"]}, 1, 0]}},
                }
            }
        ]
        results = list(db["detection_results"].aggregate(pipeline))
        stats = {"total": 0, "humans": 0, "bots": 0, "suspects": 0, "insufficient": 0, "by_verdict": {}}
        for r in results:
            verdict = (r["_id"] or "UNKNOWN").upper()
            count = r["count"]
            stats["total"] += count
            stats["insufficient"] += int(r.get("insufficient") or 0)
            stats["by_verdict"][verdict] = {
                "count": count,
                "avg_probability": _safe_probability(r.get("avg_probability")),
            }
            if verdict == "HUMAN":
                stats["humans"] = count
            elif verdict == "BOT":
                stats["bots"] = count
            else:
                # Unknown or legacy verdicts must remain represented so the
                # category counts always add up to the reported total.
                stats["suspects"] += count
        return stats
    except Exception as e:
        logger.error(f"[DB] Stats failed: {e}")
        return None
