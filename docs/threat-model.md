# Threat model

## What we protect
User accounts on a single sign-on service, and whatever sits behind them, such as files and billing details.

## Who attacks, and what they have
Someone who already has the **correct password**, from phishing, a leak or password reuse. The password check passes, so only the context of the login can give them away. They do not control the user's device or our logs.

## Rules and weights
Weights reflect how hard each signal is for a real user to trigger by accident and for an attacker to avoid. They were set from this page, before any rule result was seen and without using takeover labels.

| Reason code | Fires when | Weight | Why this weight |
|---|---|---|---|
| `NEW_COUNTRY` | Country never seen for this user | 40 | Strongest sign: most people rarely change country |
| `FAILED_BURST` | 3+ failures in the last hour, or 10+ in 24 hours | 25 | Suggests guessing, but people mistype too |
| `NEW_DEVICE_TYPE` | Device type never seen | 20 | People do buy new devices, but not often |
| `NEW_NETWORK` | Network provider (ASN) never seen | 15 | Travel and mobile data trigger it |
| `NEW_SOFTWARE` | Operating system or browser never seen | 15 | Changing browser is ordinary |
| `NEW_IP` | IP address never seen | 10 | Home and mobile IPs change all the time |
| `UNUSUAL_HOUR` | Under 5% of logins fall in this 6-hour block, after 10+ logins | 5 | Weak: habits vary and dataset times contain noise |

Weights add up. A login at or above the threshold is challenged. The threshold is the lowest one that challenges at most 5% of successful logins in the train period.

"Unknown" values never count as new and never fire a rule.

## Attackers

| Attacker | Should fire | Will probably miss |
|---|---|---|
| **(a) New IP and device** | `NEW_IP`, `NEW_NETWORK`, `NEW_DEVICE_TYPE`, `NEW_SOFTWARE`; also `NEW_COUNTRY` from abroad. Score about 60 to 100 | Attackers whose device type, system and browser happen to match the user's |
| **(b) Same country** (local proxy or VPN) | `NEW_IP`, `NEW_NETWORK`, often `NEW_SOFTWARE` or `NEW_DEVICE_TYPE`. Score about 25 to 60 | Attackers on the user's own provider with common software |
| **(c) Same country and device** | `NEW_IP`, usually `NEW_NETWORK`. Score about 10 to 25 | Most of them: this looks like a user on a new Wi-Fi network |
| **(d) Replay of an old login** (every value copied) | Nothing directed at it; perhaps `UNUSUAL_HOUR` or `FAILED_BURST` | Nearly all of them |

## Known gaps
- **No history:** a first-ever login has nothing to compare with, so only `FAILED_BURST` can fire. Takeovers of these accounts will mostly be missed.
  - *Correction, 27 December 2026:* they are **all** missed, not mostly. `FAILED_BURST` gives only 25 points, below the limit of 45, and the live API never asks for a code on a user's first login. In the final test this was 5 of the 16 labelled takeovers. The sentence above is kept as it was written before the results.
  - *Change, 27 December 2026:* logins are now deleted after 90 days. An account that nobody used for that long would look like a first login, and a thief would get in. So an account that has logged in before, or is older than 30 days, always needs a code when it has no history. That also holds when its only login was judged a takeover. Only the first login of a new account still gets in without one.
- **Forgotten habits:** after 90 days an old country, device or network counts as new again. Real users get more questions, for example after a yearly holiday. We have not measured how many.
- **Poisoned history:** an undetected takeover enters the user's history and makes the attacker look familiar later.
- **Lockout pressure:** an attacker can trigger `FAILED_BURST` on purpose to annoy a real user.

## Someone who takes over the app
The app's database user has no right to delete. It can call three fixed functions, and their limits are in a table that only the owner can write.

| They try to | What happens |
|---|---|
| Delete all accounts | The database stops after 10 in an hour. They could still delete 10 every hour until someone notices |
| Delete all logins | Only logins older than the limit go, and they cannot change the limit |
| Edit or delete a verdict in the log | Refused. Entries go only after 365 days. When an account is deleted, its entries lose the link to it and the note |
| Remove an analyst | Refused. Only the owner can, and the log keeps a random ID for them |
| Read data | Not stopped. The app needs to read it |
| Add an account for themselves | Refused for real users and analysts. The app can only add demo users. The owner creates the others with a command |
| Change a verdict without a trace | Refused. The database wants the matching log entry in the same transaction |
| Add logins or log entries that are false | Not stopped. The app needs to add rows, and the database cannot check which analyst really clicked. It cannot change an existing password or role, and cannot edit or delete a log entry |

## Out of scope
- Session theft after login, such as stolen cookies
- Malware or remote control on the user's own device
- Attackers who also defeat MFA, SIM swaps and account recovery abuse
- Insiders, except for the limits above, and other attacks on the service itself
- People who share an account with permission
