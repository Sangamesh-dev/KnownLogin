# Week 3: machine learning and the final test

> **Note, added 27 December 2026.** "Real takeovers" below means takeovers that are **labelled** in a synthesized research dataset. "Week 1" to "week 5" are names of stages. Nothing else in this file was changed.

**The rules stay live.** XGBoost caught far more *simulated* attacks, but only 4 of the 11 *real* test takeovers with history, against 9 for the rules. `docs/decision-rule.md` requires at least as many, so XGBoost fails, and so does Freeman. The data is artificial, and 11 cases are too few to prove which method is better in the real world.

The test period (12 October to 30 November 2020) was opened once, with locked commit `4118a22`. The run did not crash or need a rerun, and nothing was changed afterwards.

## Decision

| Condition | XGBoost against rules | Freeman against rules | XGBoost against Freeman |
|---|---|---|---|
| Challenge rates used | 4.21% and 4.21%: pass | 3.86% and 4.21%: pass | 3.86% and 3.86% (matched) |
| A to C average | +23.2 points (22.6 to 23.9): pass | +6.5 (6.0 to 7.0): pass | +15.8 (15.3 to 16.3): pass |
| Worst single type | +0.0 on D: pass | -0.4 on C: pass | -0.0 on D: pass |
| Real takeovers (of 16) | 4 against 9: **FAIL** | 4 against 9: **FAIL** | 4 against 4: pass |
| **Result** | **Fails** | **Fails** | Passes |

These rates were matched on the test logins, for this decision only. Freeman is 0.34 points lower because of tied scores. XGBoost was chosen over Isolation Forest on validation.

## Simulated attacks, test period

Thresholds come from train. Brackets are 95% intervals over 9,997 victims (3 dropped). "Random" is the share of returning users challenged.

| | Rules | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|
| **Threshold drift:** challenged in train | 4.50% | 3.97% | 5.00% | 5.00% |
| Challenged in validation | 4.88% | 4.54% | **9.36%** | 5.60% |
| Challenged in test | 4.21% | 3.86% | **9.63%** | 4.98% |
| **Random would catch** (test) | 5.2% | 4.8% | 11.9% | 6.1% |
| A: new IP and device, any country | 65.5% (64.6–66.5) | 72.2% (71.3–73.1) | 72.2% (71.3–73.1) | 90.0% (89.4–90.6) |
| B: same, usual country | 32.6% (31.7–33.5) | 45.9% (44.9–46.9) | 46.2% (45.2–47.2) | 83.5% (82.8–84.2) |
| C: new IP, copied device | 0.4% (0.3–0.6) | 0.0% (0.0–0.0) | 7.1% (6.6–7.7) | 0.8% (0.7–1.0) |
| D (control): replayed old login | 0.0% (0.0–0.0) | 0.0% (0.0–0.1) | 3.3% (3.0–3.7) | 0.0% (0.0–0.0) |
| **Average of A to C** | 32.8% (32.4–33.3) | 39.4% (38.9–39.8) | 41.8% (41.2–42.4) | **58.1%** (57.7–58.5) |
| *Comparison only:* at rules' rate | 32.8% | 39.4% | 27.6% | 56.1% |

**XGBoost catches fewer type C attacks (0.8%) than random challenges would (6.1%).** It trained only on A and B, which almost always have a new device, system or browser, so it learned that familiar ones mean safe. Type C uses the victim's usual country and device. No method has skill on C.

**Isolation Forest's threshold does not hold:** it challenges almost twice the 5% it was set to, so its extra catches cost users far more. One cause is that the time since the last login keeps growing.

## Real takeovers, test period

| Caught | Rules | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|
| With history | **9 of 11** (52–95%) | 4 of 11 (15–65%) | 10 of 11 (62–98%) | 4 of 11 (15–65%) |
| All successful | 9 of 16 (33–77%) | 4 of 16 (10–49%) | 10 of 16 (39–82%) | 4 of 16 (10–49%) |
| *Comparison only:* at the rules' rate | 9 of 11 | 4 of 11 | 7 of 11 | 4 of 11 |

**Why XGBoost missed them** (looked at afterwards): 9 of the 11 came from a new country, which the rules weigh most. But 8 of the 11 used a device type, system and browser the user already had, including all 7 XGBoost missed. Only 1% of its training attacks did.

## Walk-forward: real takeovers, June to November

Number caught (share of all logins challenged that month). First-ever logins are never challenged, so all catches have history. Each month sets its own threshold from earlier data: for the rules, 40 in June and 45 in the other months.

| Month | With history / all | Rules | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|---|
| June | 10 / 16 | 7 (6.7%) | 3 (5.8%) | 8 (9.8%) | 3 (6.9%) |
| July | 7 / 10 | 4 (5.6%) | 3 (4.9%) | 5 (9.5%) | 2 (7.3%) |
| August | 13 / 17 | 13 (5.1%) | 12 (4.8%) | 13 (9.3%) | 12 (6.6%) |
| September | 13 / 16 | 10 (4.9%) | 6 (4.4%) | 11 (8.8%) | 8 (5.0%) |
| October | 12 / 14 | 9 (4.4%) | 6 (4.2%) | 11 (8.4%) | 5 (5.3%) |
| November | 5 / 8 | 4 (4.0%) | 0 (3.7%) | 5 (7.8%) | 1 (4.5%) |
| **Pooled, of 60** | | **47** (66–87%) | 30 (38–62%) | 53 (78–94%) | 31 (39–64%) |
| **Pooled, of 81** | | **47** (47–68%) | 30 (27–48%) | 53 (55–75%) | 31 (28–49%) |

**Not independent proof:** it contains all 16 test takeovers and overlaps validation. It did not affect the decision.

## Recipe checks: XGBoost, simulated attacks, validation, at the rules' rate

| | A | B | C | A to C |
|---|---|---|---|---|
| As chosen | 87.5% | 79.9% | 0.8% | 56.1% |
| Trained on A only | 87.7% | 79.3% | 0.3% | 55.8% |
| Without `new_ip` | 81.6% | 69.8% | 0.1% | 50.5% |
| Without device and software features | 66.3% | 45.4% | 45.7% | 52.5% |
| Trained on all normal logins | 87.7% | 79.9% | 0.4% | 56.0% |

## How it was done, and limitations

- **Training:** Isolation Forest used all train logins with history. XGBoost used 60,000 normal logins and 39,995 A and B attacks. No real label was used, so 46 real takeovers with history sit among the "normal" train logins.
- **Sampling mistake:** our first way to sample normal logins (one random login per user) made the simulator's fingerprint worse. We found this before training any model, and switched to the victims' own sampling method. XGBoost then could not tell the two apart (AUC 0.491; 0.5 is a coin flip).
- **Validation is optimistic:** all 24 settings (in `configs/models.json`) were compared on it, with type C.
- **Labels cover only noticed takeovers:** the dataset README and paper say an incident response team identified them, but not how, or whether any were missed. Our inference: if foreign logins are easier to notice, the labels favour rules that react to new countries.
- **Most used by XGBoost:** `browser_share` 33%, `new_ip` 30%, `new_os` 21%.
- **Weak spots:** the rules catch almost no C or D, so "not worse on C or D" is easy to pass. `no_history` is always 0 in training, so only 11 of the 12 inputs carry information.
- **Tests:** we broke the code on purpose in 19 ways. Tests caught 18 at first and all 19 after we added more.
- **Model files:** XGBoost is saved as JSON. Isolation Forest needs joblib (pickle-based), so its hash is checked first.
- **Future work:** the version without device features, and simulated attacks from a new country with a familiar device. Both need new data, because this test period is now used.
- **Saved winner:** `models/live/` holds the rules, version 1.0.0, threshold 45 (from train only) and a file hash.
- **Commands** (`python` in `.venv`): `-m knownlogin.tune`, `-m knownlogin.final --open-test`, `-m knownlogin.walkforward`, `reports\week3_takeovers.py`.
