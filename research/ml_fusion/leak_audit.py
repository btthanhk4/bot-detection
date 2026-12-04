"""Find features whose *missingness* depends on the teacher verdict (pipeline leakage)."""
import pandas as pd
from distill import load
from fusion import META, SPLIT, group_of

df = load()
tr = (df["t"] < SPLIT) & df["label"].isna() & df["verdict"].isin(["BOT", "HUMAN"]) & (df["verdict_mapped"] == 0)
d = df[tr]
bot = d["verdict"] == "BOT"
rows = []
for c in [c for c in df.columns if c not in META and group_of(c)]:
    na_bot = d.loc[bot, c].isna().mean()
    na_hum = d.loc[~bot, c].isna().mean()
    rows.append((c, group_of(c), round(100 * na_bot, 1), round(100 * na_hum, 1), round(abs(na_bot - na_hum) * 100, 1)))
r = pd.DataFrame(rows, columns=["feature", "group", "missing_BOT_%", "missing_HUMAN_%", "gap"]).sort_values("gap", ascending=False)
print(r[r.gap >= 10].to_string(index=False))
print("mm_enough by verdict:", d.groupby(bot)["mm_enough"].mean().round(3).to_dict())
e = d[d["mm_enough"] == 1]
print("among mm_enough: lstm missing by verdict", e.groupby(e["verdict"])["mm_lstm"].apply(lambda s: round(s.isna().mean(), 3)).to_dict(), "n", e["verdict"].value_counts().to_dict())
