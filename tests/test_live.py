import json
from pathlib import Path

from knownlogin import audit, models, rules
from test_simulate import World, crowd

LIVE = Path("models/live")


def test_the_saved_winner_loads_and_gives_the_same_scores(tmp_path):
    live = json.loads((LIVE / "live.json").read_text(encoding="utf-8"))
    assert (live["method"], live["threshold"], live["version"]) == ("rules", 45, "1.0.0")
    assert live["sha256"] == models.file_hash(LIVE / live["file"])
    assert live["inputs"] == list(models.INPUTS)

    saved = json.loads((LIVE / live["file"]).read_text(encoding="utf-8"))["rules"]
    points = " + ".join(f"if({r['condition']}, {r['weight']}, 0)" for r in saved)
    World(tmp_path / "w", crowd(users=100))
    with audit.connect(tmp_path / "spill") as con:
        rules.score(con, tmp_path / "w/features", tmp_path / "w/events.parquet")
        total, wrong = con.execute(f"""
            SELECT count(*), count(*) FILTER (score IS DISTINCT FROM {points})
            FROM scored JOIN '{(tmp_path / "w/features").as_posix()}/*.parquet' USING (row_id)
            """).fetchone()
    assert total > 100 and wrong == 0
