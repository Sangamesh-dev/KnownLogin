# Week 1: is the data good enough?

## Result: FIX (continue, with limits on what we can claim)

| Check | Measured | Result |
|---|---|---|
| Successful takeovers in test, with earlier history | 11 | **FIX** (10 to 29) |
| Leakage tests | all pass | GO |
| Validation challenge rate | 4.88% | GO (6% or less) |

The worst row decides. **Detection: not measured yet.**

**What FIX means here.** The cutoffs stay as they are and the project continues. Final results must be shown as "caught X of N" with a 95% confidence interval, side by side for the 11 test takeovers with history **and** for all 16 successful test takeovers. The first number is never shown alone. Eleven are too few to prove that ML beats the rules. See `docs/evaluation-plan.md`.

## The split was changed after seeing takeover counts

The original plan (A) split the whole file. Its test period held no takeovers at all, which means STOP. We then moved to option B: the same 60/20/20 rule by login rows, using only data before 1 December 2020.

| | A: whole file | B: approved and frozen |
|---|---|---|
| Validation starts | 2020-10-20 16:35:30.878 | 2020-08-11 04:50:09.757 |
| Test starts | 2020-12-24 05:35:23.869 | 2020-10-12 13:09:43.204 |
| Takeovers: train / validation / test | 130 / 11 / **0** | 90 / 35 / **16** |
| Successful with history: train / validation / test | 79 / 7 / **0** | 46 / 29 / **11** |

This choice was made **after** seeing the counts, so it is weaker than a choice made in advance. B was the only alternative tried. The reason for it is that the last labelled takeover is on 23 November 2020, while logins run to 28 February 2021. Missing labels are the likely explanation, but this is not proven. Data from 1 December 2020 onwards is counted in the audit and used for nothing else.

## What is in the data

The data is **artificial**: synthesized from real login behaviour. The authors say not to use it in production systems, and good results here would not prove the approach works on real accounts.

- 31,269,264 logins by 4,304,857 users: 12,541,442 successful and 18,727,822 failed.
- 141 takeovers of 138 users. 140 were successful, and 86 of those had an earlier successful login.
- 1,707,596 users have only one login, and 1,000,355 never logged in successfully. There are no duplicate rows.
- Missing: round-trip time in 29,993,329 rows, and device type in 1,526. A further 867,371 device types are marked "unknown" and 2,883,889 operating systems "Other". Unknown values never count as new.
- Artificial values: 1,457,824 rows with ASN 500000 or more, and 7,291,335 with a 10.x IP address.

## Rules on successful logins

The 7 rule weights were committed before any result. A login is challenged at a score of **45** or more. The next lower score, 40, would challenge 5.77% of train logins, so tied scores keep us under the 5% limit at 4.50%.

| Challenge rate | Train | Validation |
|---|---|---|
| **All successful logins** (used for the check) | 4.50% | **4.88%** |
| Only logins with history (returning users) | 6.71% | **6.15%** |
| First logins | 0% | 0% |
| All, without the very active account | 4.50% | 4.88% |

**Returning users are challenged more often than the headline rate suggests.** First logins are 21% of validation logins and are never challenged, which pulls the overall rate down.

One account holds 14,025,899 rows, 44.9% of the file, but only 4 successful logins. It was kept. It barely affects the challenge rates, but its failures do shift the row-based cutoffs.

## How leakage is prevented

A row sees only strictly earlier logins, and "known" values come from earlier successful logins only. Feature code reads a file without labels. No features were built for the test period. The fast version matches a slow, simple Python version on random data, on a sample of real users, and on the very active account with its millions of failures.

An undetected takeover can enter a user's history and make the attacker look familiar. Removing it would need the labels, which would be leakage, so it stays.

## What surprised us

- The takeover labels stop three months before the logins do.
- First logins can never be challenged: only one rule can fire, and it is worth 25. The 5 test takeovers without history will therefore all be missed by these rules.
- Two rule combinations, both including a new device type, cause 86% of validation challenges. A same-country attacker with the user's device type scores at most 40, and gets through, unless there is also a burst of failures or an unusual hour.
- 36% of validation logins come from an IP address that is new for that user, so a new IP alone says little.

## Still unknown

- How many takeovers the rules catch.
- Whether there really were no takeovers after November 2020, and whether some earlier ones were never labelled.
- Whether time features mean much, since the authors added randomness to the timestamps.

## Reproduce it

Run from the project folder, after the setup in `README.md`. Results are saved as JSON in `data/processed/full/`.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.audit
.\.venv\Scripts\python.exe -m knownlogin.audit --sample
.\.venv\Scripts\python.exe -m knownlogin.split
.\.venv\Scripts\python.exe -m knownlogin.features
.\.venv\Scripts\python.exe -m knownlogin.rules
.\.venv\Scripts\python.exe -m pytest
```
