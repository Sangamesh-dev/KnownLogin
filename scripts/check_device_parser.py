"""How often does the live device parser agree with the research data?

    python scripts/check_device_parser.py

Uses the User-Agent strings of successful logins in the train period. No labels are read, and
nothing from the dataset goes into the app.
"""

import duckdb

from knownlogin.audit import PROCESSED
from knownlogin.split import load_split
from knownlogin_api import client

SAMPLE = 100_000

con = duckdb.connect()
rows = con.execute(f"""
    SELECT "User Agent String", "Device Type", "OS Name and Version", "Browser Name and Version"
    FROM (FROM '{(PROCESSED / "full/raw.parquet").as_posix()}'
          WHERE "Login Successful"
                AND "Login Timestamp" < TIMESTAMP '{load_split()["validation_start"]}')
    ORDER BY hash("index", 'parser') LIMIT {SAMPLE}""").fetchall()

parsed = {agent: client.device(agent) for agent in {row[0] for row in rows}}
same, wrong = [0, 0, 0], [{}, {}, {}]
everything = 0
for agent, kind, system, browser in rows:
    # An empty device type means that the original parser failed, so nothing is known.
    expected = ((client.known(kind), client.family(system), client.family(browser))
                if (kind or "").strip() else (None, None, None))
    everything += expected == parsed[agent]
    for i, pair in enumerate(zip(expected, parsed[agent])):
        same[i] += pair[0] == pair[1]
        if pair[0] != pair[1]:
            wrong[i][pair] = wrong[i].get(pair, 0) + 1
print(f"{len(rows)} logins, {len(parsed)} different User-Agent strings")
for name, count, pairs in zip(("device type", "system", "browser"), same, wrong):
    print(f"{name}: {count / len(rows):.1%} agree. Most common differences (data, live):")
    for pair, n in sorted(pairs.items(), key=lambda item: -item[1])[:4]:
        print(f"    {pair}: {n / len(rows):.1%}")
print(f"all three: {everything / len(rows):.1%}")
