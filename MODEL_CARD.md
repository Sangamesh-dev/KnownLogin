# Model card

Four methods were compared. Each gives a login with the right password a score. From a cutoff on, the user is asked for a code. **The rules are live.** The other three are not part of the app.

All numbers come from [reports/week3_results.json](reports/week3_results.json) and [configs/models.json](configs/models.json). A test rebuilds the tables from the first file. The data behind them is artificial: see the [data card](DATA_CARD.md).

## The four methods

| Method | What it does | How it was made | Uses attacks in training? |
|---|---|---|---|
| **Rules** (live, version 1.0.0) | Seven rules, such as "first login from this country" (40 points) or "first login from this IP address" (10). A code is needed from 45 points | The points were written down before any result. The cutoff comes from the train period | No |
| **Freeman-style score** | Compares how usual a value is for this user with how usual it is for everyone | Counts from earlier logins. Based on Freeman et al. 2016, but not a copy of their method | No |
| **Isolation Forest** | Finds logins that differ from most others. 100 trees, 256 logins each | All train logins with history | No |
| **XGBoost** | Learned to tell normal logins from attacks. 200 trees, depth 5 | 60,000 normal logins and 39,995 simulated attacks of types A and B | Yes, only simulated ones |

Both ML models use the same 12 features. None of them is the user ID, the raw IP address, the region or the city. No method learned from a real takeover label. We compared 24 settings on the validation period.

## How they were tested

- **Train** ends on 11 August 2020, **validation** on 12 October 2020, **test** on 30 November 2020.
- Each cutoff was set on the train period, to ask for a code at no more than 5% of successful logins.
- The settings were locked in commit `4118a22`. Then the test period was opened once, and nothing was changed afterwards.
- There are two sets of results, and they disagree. We always show both.

### Labelled takeovers, test period

Takeovers that the incident response team of the original service noticed. In brackets: 95% intervals.

| Caught | Rules (live) | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|
| With login history | 9 of 11 (52 to 95%) | 4 of 11 (15 to 65%) | 10 of 11 (62 to 98%) | 4 of 11 (15 to 65%) |
| All | 9 of 16 (33 to 77%) | 4 of 16 (10 to 49%) | 10 of 16 (39 to 82%) | 4 of 16 (10 to 49%) |

The other five were the first login of an account. No method can compare those with anything.

As a second look, we repeated this for each month from June to November, always with earlier data only. Together the rules caught 47 of 60 with login history (47 of 81 in total), Freeman 30, Isolation Forest 53 and XGBoost 31. This is not independent proof: it contains the same 16 takeovers.

### Simulated attacks, test period

Attacks that we built ourselves, for 9,997 victims. "By chance" is what the same number of random questions would catch.

| Caught | Rules (live) | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|
| Type A | 65.5% | 72.2% | 72.2% | 90.0% |
| Type B | 32.6% | 45.9% | 46.2% | 83.5% |
| Type C | 0.4% | 0.0% | 7.1% | 0.8% |
| Type D | 0.0% | 0.0% | 3.3% | 0.0% |
| Average of A to C | 32.8% | 39.4% | 41.8% | 58.1% |
| By chance | 5.2% | 4.8% | 11.9% | 6.1% |
| Successful logins that needed a code | 4.2% | 3.9% | 9.6% | 5.0% |

- **A:** new IP address and new device, any country
- **B:** the same, in the usual country
- **C:** new IP address, but the usual country and a copied device
- **D:** a replay of an earlier login. This is a control, because nothing in it belongs to an attacker

## Why the rules went live

Before we simulated any attack, we wrote down [when ML may replace the rules](docs/decision-rule.md). One condition was that it catches at least as many labelled takeovers as the rules. XGBoost caught 4 of 16 and the rules 9 of 16, so it failed. Freeman failed for the same reason. We had chosen XGBoost over Isolation Forest on validation, so Isolation Forest was not a candidate in the final test. It caught 10 of 16, but it asked for a code at 9.6% of logins, almost twice the limit.

**This does not prove that the rules are better.** Sixteen cases are too few, and the intervals overlap. The labels may also favour the rules: a login from abroad is easier to notice, and the rules give it the most points.

## Known weaknesses

- **No method has skill on type C.** The rules catch 0.4% and XGBoost 0.8%, less than chance.
- **XGBoost learned our recipe.** Its training attacks almost always had a new device, system or browser. So it trusts familiar ones, and the takeovers it missed all used familiar ones.
- **Isolation Forest does not keep its cutoff.** It was set to 5% and reached 9.36% in validation.
- **The live rules see other data than the tested ones.** Logins are deleted after 90 days, judged takeovers leave the history, and devices are recognised by another program. We have not measured what this changes. See [the study](docs/study.md#where-live-differs-from-what-we-tested).
- **We do not know who is asked more often.** People who travel or change devices are. The data has no age, gender or other groups to check.

## What they must not be used for

- Protecting real accounts. Nothing here was tested with real users.
- Blocking or punishing someone. A high score means "ask for a code", not "this is a thief". Only wrong codes lock an account.
- Judging people: for hiring, credit, insurance, watching staff or tracking where someone is.
- Claims about real attackers. "58.1%" is about attacks that we made up.
- Deciding alone in a serious case. A person must be able to look at it.
