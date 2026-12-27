# Privacy

KnownLogin was designed with GDPR principles in mind: collect little, say why, delete on time, and let people see and delete their data. It is a demo project. No lawyer has checked it, and this page is not legal advice.

The app shows the short version at `/privacy`.

## What is stored

| Data | Purpose | How long | Likely legal basis |
|---|---|---|---|
| **Account:** name, role, date, whether anyone ever logged in, password as an Argon2 hash, encrypted authenticator secret | Logging in | Until the account is deleted | Contract, Art. 6(1)(b) |
| **Logins:** time, IP address, country, internet provider, type of device, system, browser, the measured features, points, reasons, decision, result and verdict | Comparing the next login with them | 90 days | Legitimate interest in secure accounts, Art. 6(1)(f) |
| **Tries with an unknown name:** the same, without the name | Noticing password guessing | 90 days | Legitimate interest |
| **Analyst log:** who, when, which verdict or unlock, and a note | Checking the analysts' work | 365 days | Legitimate interest |
| **Times of wrong codes, and the lock** | Stopping people who guess codes | Until the next right code, or until the account is deleted | Legitimate interest |
| **Session and waiting code** (Redis, in memory) | Staying logged in | 30 minutes, and 5 minutes for the code | Contract |
| **Request limits:** a hash of the IP address, the name or the user number, with a count (Redis) | Stopping floods of requests | 1 minute | Legitimate interest |
| **Request log:** time, method, route name, status, duration | Seeing attacks and faults | About 2 weeks | Nothing in it names a person |

The legal bases are our best guess. A company has to decide them itself, and write down why its interest weighs more than that of the people it watches.

Not stored: the password itself, codes, the full browser text (User-Agent), or the name someone typed if no such account exists.

Demo visitors get a temporary user with invented addresses and devices. It is deleted after an hour, with its logins and notes. A visitor's real IP address is only used for the request limits. A note can hold anything a visitor types, so the page asks them not to write real names.

## Cookies

| Cookie | Purpose | How long |
|---|---|---|
| `__Host-session` | Keeps you logged in | 30 minutes |
| `__Host-challenge` | Ties the code to the browser that asked for it | 5 minutes |
| `__Host-visitor` | Demo only: finds the temporary user again | 1 hour |

All three are needed for something the person asked for, and none is used to follow anyone. So there is no cookie banner: there would be nothing to choose. The browser also saves the word `light` or `dark` if someone picks a theme. It is never sent to the server. A test compares this list with the code.

## Choices we made

### Old logins are deleted after 90 days

This changes the scoring. A country, device or network that someone last used more than 90 days ago counts as new again, so real users get more questions, for example after a yearly holiday. We have no numbers for this, because our tests used the full history.

If nobody used an account for 90 days, no logins are left to compare with. The first login of a new account gets in without a code, and a thief could have used that. So the database remembers for each account one more fact: whether anyone ever completed a login (yes or no). An account that did, or that is older than 30 days, always needs a code when it has no history. The fact stays until the account is deleted.

### Deleting an account removes the person, not the verdict

`delete_account` removes the account and all its logins at once. In the analyst log, the entries about this person stay until their 365 days are over, but they lose the link to the account, the link to the login and the note. What stays is that a certain analyst gave a certain verdict at a certain time. Without that, nobody could check the analysts' work. Notes go because they can name people.

### Analysts cannot delete themselves

Otherwise one could give a false verdict and then erase who gave it. Only the owner can remove an analyst, with a command. The log then shows one random ID in place of the analyst, so their actions stay linked to each other. This is a pseudonym, not anonymous: someone who remembers who worked that day may still guess the name.

### At most 10 accounts can be deleted in an hour

The limit is inside the database, where the app cannot change it. Someone who takes over the app then cannot wipe all users quickly. The price is that a real person may have to wait an hour. The page tells them so.

### The download leaves out the points

"Download my data" gives the account, all logins, each decision and the reasons in plain words. It leaves out:

- **the points of each login and the cutoff.** We hide them from normal users on every page, because a thief who knows them can plan a login that stays below. The reasons do say what was unusual.
- **the password hash and the authenticator secret.** They would help a thief and tell the person nothing.
- **what analysts wrote, and their names.** Notes can contain points or name other people.

The file lists what is missing and says that a person will check requests for more. The GDPR gives people a right to their data and to useful information about automated decisions, with limits that protect others. Whether security is a good enough reason to leave out the points is a legal question. **A real company should check this choice with a privacy lawyer.**

### The request log names nobody

The usual access log holds IP addresses and full web addresses, so we replaced it with a smaller one. It shows, for example, how often `/auth/login` was refused in a minute, but not who tried. Each minute it counts refused logins and hit limits. This is enough to notice an attack, but not to trace it. Logins with a wrong password are in the database with their IP address for 90 days. Tries that hit a limit are only counted.

## Asking for a person

A program decides whether a login needs a code. It can be wrong. A person who cannot get in can ask the owner of the service to have a human look at it. An analyst can then see the login with its reasons, judge it, and unlock an account that was locked after wrong codes.

This demo has no form for such a request. A real service needs a contact address on the login page itself, because people who cannot log in cannot reach a page behind it.

## What is encrypted

| | |
|---|---|
| Passwords | Not readable: Argon2 hash |
| Authenticator secrets | Encrypted. The key is in the `.env` file, not in the database |
| A demo visitor's password in Redis | Encrypted with the same key |
| Session and code tokens in Redis | Only a hash |
| **Names, IP addresses, logins and notes in Postgres** | **Not encrypted by the app** |
| **Traffic between the containers** | **Not encrypted.** It stays inside Docker on one computer |
| **Traffic from the browser** | **Not encrypted on localhost.** Anywhere else, the owner has to add HTTPS |
| **The disk and backups** | **Not encrypted by the app** |

## Risks

- **The history is a record of where people were.** Country, IP address and time show travel and habits. This is why it is deleted after 90 days and why other users never see it.
- **Analysts can see every user's logins.** Their verdicts and unlocks are logged, but not what they look at.
- **Real people get asked for a code more often if they travel or change devices.** That is unfair to some. We have not measured who is affected.
- **Backups keep deleted data.** Deleting an account does not change a backup made before. Someone who restores one also brings deleted people back.
- **The owner can see and change everything.** Our limits stop the app, not the person who runs the database.
- **Someone who loses their authenticator cannot use the download or delete button,** because both need a code. The owner has to help them.
- **Someone who takes over the app can read the data.** The app needs to read it to work.

## What a real company would still need to do

1. Decide the legal bases with a privacy lawyer, and weigh the interests in writing.
2. Check whether it needs a data protection impact assessment (Art. 35). Watching logins of many people points that way.
3. Check whether asking for a code or locking an account counts as an automated decision with serious effects (Art. 22).
4. Name who is responsible and how to reach them, and tell people about their right to complain to an authority. The page in this demo does neither.
5. Keep a record of processing (Art. 30), and have contracts with the hosting provider and others who handle the data.
6. Plan for a data breach: who decides, and who tells the authority within 72 hours (Art. 33).
7. Encrypt the disk, the backups and all connections, and delete old backups on a schedule.
8. Answer requests from people who cannot log in, and correct wrong data when asked.
9. Log which analyst looked at whose logins.
10. Measure how many real users are asked for a code, and whether some groups are asked more often.
