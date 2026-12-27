# Decision rule: may ML replace the rules?

> **Note, added 27 December 2026.** "Real takeovers" below means takeovers that are **labelled** in a synthesized research dataset. "Week 1" to "week 5" are names of stages. Nothing else in this file was changed.

Written in week 2, before any attack was simulated or scored. It will not be changed after results exist.

In week 3, an ML model replaces the rules **only if all four conditions hold**. Otherwise the rules stay live, and we publish that result.

1. **Same challenge rate.** Both methods challenge the same share of successful logins in the test period, within 0.1 percentage points.
2. **Clearly better on average.** On simulated attacks in the test period, average detection over types **A, B and C** is at least 5 points higher than the rules, and the 95% interval of that difference is above 0.
3. **No hidden loss.** It is not more than 2 points worse on any single type: A, B, C or D.
4. **Real takeovers.** It catches at least as many of the 16 successful real takeovers in the test period as the rules do.

## The attack types
| Type | What the attacker looks like |
|---|---|
| A | New IP and new device, any country |
| B | New IP and new device, in the victim's usual country |
| C | New IP, but the victim's usual country, device type, system and browser |
| D | Replay: IP, network and device copied from an earlier login by the victim |

## Why D is a control and not in the average
In a type D attack, the network and device come from the user's own past logins, and the time and failure counts are the user's real ones. Nothing in it belongs to an attacker. Whatever is "detected" is mostly the same challenge that real users get by chance. Counting it would reward noise, so D is always reported separately. It still counts in condition 3, because a method that gets worse on D deserves a look.

## How the numbers are calculated
- **Victims:** 10,000 users with history, from a pool never used for training or validation attacks. Only victims for whom all four attack types could be built count in averages and intervals. The number dropped is reported.
- **Interval in condition 2:** victims are resampled 2,000 times with a fixed seed, keeping each victim's results for both methods together. The interval runs from the 2.5th to the 97.5th percentile of the difference.
- **Conditions 3 and 4** use the plain measured values.
- **First-ever logins** are never challenged by any method, so at most 11 of the 16 real takeovers can be caught.

## Matching the challenge rate
For this decision only, the ML cutoff is set on the test-period logins so that its challenge rate matches the rules' actual rate there. This uses no takeover labels. It answers one question: which method ranks logins better at the same cost to users?

It is labelled **"comparison only"**. A live system cannot do this, because a live threshold can only come from earlier data. The main result in `docs/evaluation-plan.md`, with thresholds from the train period, is unchanged and is always reported next to it.

## Skill compared with random challenges
Challenging returning users at random would also catch some attacks: exactly the share of returning users it challenges. Every detection rate is shown next to that number. A method has skill on an attack type only if the lower end of its 95% interval is above it.

---

# Added in week 3

Added on 26 December 2026, **after** the week 2 validation results were known, but **before** any ML model was trained and before any test-period result. The text above is unchanged. Where the two disagree, this section applies.

## Freeman can also replace the rules
The Freeman-style score, main version only, replaces the rules if it meets the same four conditions that ML must meet against the rules.

## ML must beat the rules and Freeman
ML goes live only if it meets all four conditions against the rules, **and** all of these against Freeman:

1. **Average:** at least 2 points higher on the A to C average, with the 95% interval of the difference above 0.
2. **No hidden loss:** not more than 2 points worse on any single type: A, B, C or D.
3. **Real takeovers:** at least as many of the 16 successful real test takeovers caught.

## Only one ML model can go live
One of Isolation Forest and XGBoost is chosen on validation, before the test period is opened: the one with the higher A to C average at the rules' challenge rate. Only that one can go live. Both are reported.

## Matching with tied scores
The challenger's cutoff is the one with the highest challenge rate that is **not above** its opponent's actual rate on the test-period logins. If tied scores leave a gap of more than 0.1 points, the challenger is at a disadvantage, so a win still counts. This means condition 1 always holds. The gap is always reported.

- **Against the rules:** Freeman and ML are matched to the rules' rate.
- **ML against Freeman:** Freeman keeps the cutoff it had against the rules, and ML is matched to Freeman's actual rate.

These cutoffs are used only for this decision and are labelled "comparison only".

## What goes live
| Result | Goes live |
|---|---|
| ML meets everything against the rules and against Freeman | ML |
| Otherwise, Freeman meets all four conditions against the rules | Freeman |
| Otherwise | The rules stay |

If ML beats the rules but not Freeman, and Freeman does not qualify either, the rules stay. The result is published either way. The live threshold comes from the train period only.

---

# Note: how XGBoost's normal logins are sampled

Added on 26 December 2026, before any model was trained and before any test-period result. It changes how XGBoost is trained, not the conditions above.

- **First choice:** one random login per user, across all train users with history, so that very active users would not be over-represented on the normal side.
- **Problem:** a check before training showed that this made the difference between normal rows and simulated victims bigger. The largest gap in the number of earlier logins rose from 0.036 (all normal logins) to 0.306, where 0 means identical. In that sample 57% had only one earlier login, against 28% of victims. The simulator's victims are not an even sample of users: people with many logins are more likely to be drawn.
- **Replacement:** the victims' exact method, including its size limit. Logins are put in a random order with a different fixed seed, each user keeps their first one, and the first 20,000 from each of the three user pools are used: 60,000 rows. The same gap is then 0.008, which is within chance.
- **Walk-forward:** every month uses the same method on that month's earlier data.
- **Not affected:** Isolation Forest trains on all train logins with history. Thresholds and challenge rates always use all real logins.
