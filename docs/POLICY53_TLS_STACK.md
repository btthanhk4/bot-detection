# Policy 53: an "iPhone" whose TLS stack is not Apple's (tls_stack_v1)

Date: 29 Nov 2026. Measured read-only on production (64,170 sessions, 10-29 Nov 2026; 5,502 sessions with a TLS
summary, captured since 20 Nov 2026).

## Rule

The gateway (nginx) reads the TLS ClientHello itself and forwards its cipher and curve lists to the API
(`server_headers.tls_client`, policy 52). On iOS every browser must use WebKit and Apple's network stack (Safari,
Chrome, Firefox and the in-app WKWebViews of Zalo, Facebook, Messenger), and that stack offers
`ECDHE-ECDSA-AES256-GCM-SHA384` as its first TLS 1.2 suite. BoringSSL (Chrome, Android WebView, Go/uTLS clones) offers
AES-128-GCM first, or ChaCha20 first on phones without AES hardware.

`TLS_STACK_MISMATCH`: the user agent claims iOS (`(iPhone`, `(iPad`, `(iPod`) and the first TLS 1.2 suite is one of
the recognised non-Apple ones. An order never seen (a future Apple release) is not judged, nor a session without a TLS
summary, nor an iPad asking for the desktop site (a Mac user agent).

It is one more browser contradiction (`client_forgery`): alone it withholds HUMAN (`mobile_risk`, SUSPECT), with
another contradiction it convicts (`forged_browser_v1`). A company proxy that re-terminates TLS would also cause it,
which is why it never convicts alone.

## Evidence

| iOS user agent, TLS stack | Sessions | Fingerprint flagged | Verdicts before policy 53 |
| --- | ---: | ---: | --- |
| Apple | 189 | 0 / 122 | 181 HUMAN, 8 SUSPECT |
| BoringSSL or ChaCha-first | 51 | 33 / 33 | 33 BOT, 13 SUSPECT, 5 HUMAN |

The three known-human iPhone sessions with a TLS summary (the author's iPhone: Safari, Safari private, Chrome) all
negotiated over Apple's stack. Most of the mismatching "iPhones" also gave themselves away elsewhere (platform
`Linux armv81` or `Win32`, a Mali or Adreno GPU, desktop fonts): Android phones and servers claiming to be iPhones.

## Candidates measured and rejected

| Candidate | Result | Decision |
| --- | --- | --- |
| Stale desktop Chrome (84-154) as a contradiction | Fingerprint flagged 54/172 of the sessions it would change, below the site's base rate; 34 of 156 interacting FP-clean desktop people run such a Chrome | Rejected |
| Desktop inert cohort (same configuration 20+ times a day, at most 5% interacting) | 254 HUMAN would become SUSPECT, Fingerprint flagged 4/51 | Rejected (people on a download page rarely interact either) |
| Inert cohort with at least half of it reached through another country's time zone | 75 sessions, Fingerprint 6/6, no people-like cohort above 0% | Parked: a single farm (Windows Chrome 154 on 26-28 Nov) |
| Firefox or Chromium claim against the TLS stack | Chromium ships many legitimate stacks (WebView, older Chrome, Cronet) | Rejected |

## Release

`CLIENT_FORGERY_RULE_GATE_V52` frozen (59 cases); six TLS fixtures (65 cases): Apple stack HUMAN, BoringSSL SUSPECT,
BoringSSL with desktop fonts BOT, an unseen order HUMAN, Android over BoringSSL HUMAN, an iPad in desktop mode HUMAN.
