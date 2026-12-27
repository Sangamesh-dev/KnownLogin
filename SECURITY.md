# Security

KnownLogin is a demo project by one person. Please do not use it to protect real accounts.

## Report a problem

Please report it privately on GitHub, not in a public issue:

1. Open the **Security** tab of this repository (GitHub may call it **Security and quality**).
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

This is our own review, with the [OWASP ASVS](https://owasp.org/www-project-application-security-verification-standard/) as a checklist. It is not a certification, and nobody else has checked it.

**What the rules miss**

- **A thief in the usual country with a copied device gets in.** The rules caught 0.4% of the ones we simulated.
- **The first login of a new account needs no code.** There is nothing to compare it with. If the account has logged in before, or is older than 30 days, a login without a history always needs one.

**Accounts: what the ASVS asks for and we do not have**

- **Nobody can change their password,** not in the app and not with a command.
- **New passwords are not compared with lists of leaked ones.** We only ask for at least 12 characters.
- **Someone who loses their authenticator cannot get back in alone.** There are no backup codes, and no command to replace the authenticator.

**If someone takes over the app**

- The app has no right to delete rows. It can only call fixed database functions.
- **They could still delete up to 10 accounts an hour.** The database stops there. The number is in a table that only the owner can write (`ACCOUNT_DELETIONS_PER_HOUR`). At that speed it is slow, but it goes on until someone notices, and nothing sends an alarm. Keep backups.
- They could make real people wait, by using up the 10 deletions.
- They could not delete analysts, newer logins, or a verdict before its time.
- **They could read all data, write false logins, lock people out and unlock accounts.** The app needs these rights to work. It cannot add a real user or analyst, or change an existing password or role.
- **They could write false entries in the analyst log, even in the name of a real analyst.** So they could also give false verdicts. The database refuses a verdict without its log entry, and the app cannot edit or delete the entry later, but it cannot check who really clicked.

**Floods**

- **Someone with about 50 IP addresses can fill the demo in a minute.** It takes 500 visitors an hour and 10 a minute from one address. Then nobody new can try it until the first visitors expire. A `/64` network of IPv6 addresses counts as one address, but someone can own many of those.
- Someone can keep a person out for a while, by trying their name again and again (10 logins a minute per name).

**Where it runs**

- The app has no HTTPS of its own. Outside of localhost it needs a proxy that adds it. We have not tested it with one.
- Names, IP addresses and logins are not encrypted in the database.
- Nobody gets an alarm. The request log counts refused logins and hit limits, but someone has to look.

More: [threat model](docs/threat-model.md), [privacy](docs/privacy.md), [architecture](docs/architecture.md).
