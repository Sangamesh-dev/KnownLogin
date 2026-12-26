# Week 2: rules against a Freeman-style score

**Every detection number here means: simulated attacks, validation period.** We built the attacks ourselves from artificial data, so nothing here shows how many real attackers would be caught. Real takeovers were not looked at, and the test period was not scored.

## Result

| | Rules | Freeman, main version | Freeman, paper's smoothing |
|---|---|---|---|
| Train challenge rate (target 4.50%) | 4.50% | 3.97% | 3.97% |
| Validation, all successful logins | 4.88% | 4.54% | 4.87% |
| Validation, returning users | 6.15% | 5.72% | 6.13% |
| **Random challenges would catch** | **6.1%** | **5.7%** | **6.1%** |
| A: new IP and device, any country | 64.9% (63.9 to 65.8) | 71.6% (70.7 to 72.5) | 33.4% (32.5 to 34.3) |
| B: same, in the usual country | 35.6% (34.7 to 36.6) | 48.4% (47.4 to 49.4) | 29.2% (28.4 to 30.1) |
| C: new IP only, usual country and device | 0.3% (0.2 to 0.4) | 0.0% (0.0 to 0.0) | 2.3% (2.0 to 2.6) |
| **Average of A, B and C** | **33.6%** (33.1 to 34.1) | **40.0%** (39.5 to 40.5) | **21.6%** (21.1 to 22.1) |
| Difference from the rules, A to C | | +6.4 points (5.9 to 6.9) | -12.0 points (-12.6 to -11.3) |
| D (control): replay of an earlier login | 0.0% (0.0 to 0.0) | 0.0% (0.0 to 0.1) | 3.8% (3.4 to 4.2) |

Brackets are 95% intervals over 9,997 victims. They cover the luck of which victims were drawn, not whether real attackers behave like ours.

- **The main Freeman version beats the rules on A and B** while challenging fewer real users.
- **No method has skill on C or D.** All of them catch fewer than random challenges would. An attacker who copies the victim's country and device gets through.
- The main version was fixed before any result. The paper's smoothing is a second, labelled version.

## The challenge rates could not be matched exactly

Freeman ran with three cutoffs: matched to the rules on train (the table), up to 5% on train, and matched on validation. The last is **comparison only**, because a live threshold can only come from earlier data. **All three caught exactly the same attacks**, because many logins have identical scores.

For the main version, 80,683 train logins share one score. The rate is 3.97% without them and 5.27% with them, with nothing in between. On validation the choice is 4.54% or 5.35%, against 4.88% for the rules. So the main version was compared at a slightly *lower* rate. At an exact match it could only catch the same or more.

The cause is our fallback: any value new to the user scores (earlier logins + 1), whether it is common or rare worldwide. The tied logins are second-ever logins from a known country and network with a completely new device.

## Where each method fails

- **Rules:** attackers in the victim's usual country. They catch 99.3% of type A from abroad but 38.4% from home. With a known country and device type, the score is at most 40, below the threshold of 45, unless there are many failures or an unusual hour. Long histories hurt them: they catch 40.9% of A to C with 1 or 2 earlier logins, but 28.4% with 10 or more.
- **Freeman, main version:** short histories, with 33.4% for 1 or 2 earlier logins and 46.6% for 10 or more. On type A it is weaker than the rules from abroad (91.4%) and better from home (56.3%).
- **Freeman, paper's smoothing:** new values that are rare worldwide. The rarer the value, the *safer* it looks, so it catches only 32.1% of type A from abroad.

## How the attacks were made

Each attack takes a real successful login by a user with history, keeps the user and time, and replaces the IP, network and device. A and B copy one real login by another user in the same period. C copies only the network and keeps the victim's usual device. D copies one of the victim's own earlier logins.

- 20,000 train victims (A and B only) and 10,000 different validation victims (all types). A third group of users is reserved for week 3.
- Could not be built: 1 A and 4 B in train, 2 B and 2 C in validation. **3 validation victims were dropped**, leaving 9,997.
- **No fingerprint found.** All 30,000 victims, put through the simulator unchanged, got exactly the features and scores of their real logins. The rules challenge them at 6.92% in train (normal: 6.71%) and 6.03% in validation (normal: 6.15%).
- The simulator was committed before any method was scored on it.

## How our Freeman-style score differs from the paper

It asks how common a value is for everyone compared with this user. It is based on Freeman et al. 2016, Eq. 7 (doi:10.14722/ndss.2016.23240) and Wiefling et al. 2022, Eq. 1 (doi:10.1145/3546069), but is **not a reproduction**:

1. No raw IP or full browser string. It uses five separate features (country, network, device type, system, browser family) instead of the paper's layered ones.
2. Unseen values fall back to their worldwide frequency. The second version uses the paper's Eq. 8 without its layers, so its weak result says little about the original method.
3. No IP reputation data, all users equally likely to be attacked, and no learned weights, because those need real takeover labels.
4. Unknown values are ignored, and first-ever logins are never challenged.

## Limitations

- A and B always have a new IP, and almost always a new device type, system or browser, because we built them that way. The exception: 1.2% of them in train and 2.7% in validation combine only values the victim had already used. **An ML model trained on them could learn our recipe** instead of real attacks.
- Attacks keep the victim's real time and failure counts. Real attackers may come at odd hours or after many failures, which the rules would notice and Freeman would not.
- Labels were not read, so a few victims or copied logins may themselves be real takeovers.
- First-ever logins are never challenged, so at most 11 of the 16 real test takeovers can be caught.

## Still unknown

- How many real takeovers either method catches, and which attack type real attackers resemble most.
- Whether ML can do better on type C, where a new IP or network is almost the only signal.
- Whether tied scores will stop two methods from matching within 0.1 points in week 3, as `docs/decision-rule.md` requires.

## Reproduce it

Run week 1 first (see `README.md`). Results go to `simulate.json` and `compare.json` in `data/processed/full/`.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.simulate
.\.venv\Scripts\python.exe -m knownlogin.compare
.\.venv\Scripts\python.exe -m pytest
```
