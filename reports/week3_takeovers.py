"""Look at the real test takeovers one by one. For the week 3 report only.

    python reports/week3_takeovers.py

Written after the test period was opened. It explains the result and changes nothing. It also
counts the catches again without the code in final.py.
"""

import json
from pathlib import Path

from knownlogin import final, models, rules
from knownlogin.audit import DATA_END, PROCESSED, connect
from knownlogin.split import load_split
from knownlogin.tune import LOCK_FILE, MODEL_FOLDER

locked = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
cuts, folder = locked["train_cutoffs"], PROCESSED / "test"
fitted = {k: models.load(saved, MODEL_FOLDER) for k, saved in locked["models"].items()}
points = " + ".join(f"CASE WHEN {condition} THEN {weight} ELSE 0 END"
                    for _, weight, condition, _ in rules.RULES)
with connect() as con:
    takeovers = final.real_takeovers(con, load_split()["test_start"], DATA_END)
    con.execute(f"""
        CREATE TEMP TABLE real AS FROM '{folder.as_posix()}/features/*.parquet'
        WHERE list_contains($rows, row_id) AND no_history = 0""", {"rows": takeovers})
    ids, X = models.matrix(con, "real", fitted["forest"].fill)
    rows = con.execute(f"""
        SELECT country_share = 0, new_device_type = 0 AND new_os = 0 AND browser_share > 0,
               {points} FROM real ORDER BY row_id""").fetchall()
    (share,) = con.execute(f"""
        SELECT avg((new_device_type = 0 AND new_os = 0 AND browser_share > 0)::INTEGER)
        FROM '{PROCESSED.as_posix()}/full/sim/features/*.parquet' f
        JOIN '{PROCESSED.as_posix()}/full/sim/attacks.parquet' a ON a.attack_id = f.row_id
        WHERE a.period = 'train' AND a.kind IN ('A', 'B')""").fetchone()
caught = {k: m.score(X) >= cuts[k] for k, m in fitted.items()}
caught["rules"] = [score >= cuts["rules"] for *_, score in rows]

print(f"{len(takeovers)} successful takeovers, {len(rows)} with history")
print("new country | known device type, system and browser | caught by")
for i, (new_country, familiar, _) in enumerate(rows):
    print(f"{new_country!s:5} | {familiar!s:5} | {', '.join(k for k in caught if caught[k][i])}")
print(f"XGBoost training attacks with a known device type, system and browser: {share:.1%}")
print("caught:", {k: int(sum(c)) for k, c in caught.items()})
known = json.loads((Path(folder) / "final.json").read_text(encoding="utf-8"))["methods"]
assert all(sum(c) == known[k]["real_takeovers"]["with_history"]["caught"]
           for k, c in caught.items()), "the two counts differ"
