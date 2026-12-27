# Security

KnownLogin is a demo project by one person. Please do not use it to protect real accounts.

## Report a problem

Please report it privately on GitHub, not in a public issue:

1. Open the **Security** tab of this repository.
2. Choose **Report a vulnerability**.

Say what you did, what happened and what you expected. The steps to repeat it help most. Please use your own copy with invented data, and do not look at data of other people.

I read every report, but I cannot promise a date. There is no reward. Only the newest version on `main` gets fixes.

## In scope

- Logging in without the right password or code
- Seeing, changing or deleting data of another user or demo visitor
- Doing something as a normal user that only an analyst may do
- Changing or removing a verdict in the log before its time
- Getting around the limits for wrong codes, requests or deleted accounts
- Passwords, codes, tokens, secrets, names or IP addresses in a log
- Running a script in another person's browser

## Out of scope

- The known limits below
- Floods of traffic, and attacks on Docker, Postgres, Redis or the computer itself
- Tricking people, or a stolen `.env` file
- Findings of a scanner without a way to use them

## Known limits

**What the rules miss**

- **A thief in the usual country with a copied device gets in.** The rules caught 0.4% of the ones we simulated.
- **The first login of a new account needs no code.** There is nothing to compare it with. An account older than 90 days with no logins left always needs one.
- **If the only login of a new account is judged a takeover, its next login counts as a first login again.** It needs no code until the account is older than 90 days.

**If someone takes over the app**

- The app has no right to delete rows. It can only call fixed database functions.
- **They could still delete up to 10 accounts an hour.** The database stops there. The number is in a table that only the owner can write (`ACCOUNT_DELETIONS_PER_HOUR`). At that speed it is slow, but it goes on until someone notices, and nothing sends an alarm. Keep backups.
- They could make real people wait, by using up the 10 deletions.
- They could not delete analysts, newer logins, or a verdict before its time.
- **They could read all data, add accounts (analysts too), write false logins and log entries, lock people out and unlock accounts.** The app needs these rights to work. It cannot change an existing password or role.

**Where it runs**

- The app has no HTTPS of its own. Outside of localhost it needs a proxy that adds it. We have not tested it with one.
- Names, IP addresses and logins are not encrypted in the database.
- Nobody gets an alarm. The request log counts refused logins and hit limits, but someone has to look.
- There is no way to change a password or replace an authenticator in the app.

More: [threat model](docs/threat-model.md), [privacy](docs/privacy.md), [architecture](docs/architecture.md).
