# Decision rule: may ML replace the rules?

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
