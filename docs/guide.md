# Using KnownLogin

The short way to start is in the [README](../README.md#run-it). This page has the details.

## Five example logins in the terminal

It takes up to a minute, because a code from the authenticator works only once:

```powershell
docker compose exec api python -m knownlogin_api.walkthrough
```

| Scenario | Points | Decision |
|---|---|---|
| `usual`: usual place and device | 0 | allow |
| `new_country_known_device`: travelling | 40 + 15 + 10 = 65 | ask for a code |
| `new_device_at_home`: a new phone at home | 20 + 15 = 35 | allow |
| `copied_device`: a thief in the same country who copied the device | 15 + 10 = 25 | allow, **missed** |
| `password_guessing_then_copied_device`: the same thief after wrong guesses | 25 + 15 + 10 = 50 | ask for a code |

A score of 45 or more asks for a code. Every scenario starts from the same invented history, so it always gives the same result.

## The demo

- Each visitor gets a temporary user with 40 invented earlier logins. After an hour it is deleted, with its logins and verdicts.
- Visitors see and judge only their own logins. The sample logins are the same for everyone and read-only.
- Internet providers have invented names. One click is enough for a verdict, because the note is already filled in. In normal mode an analyst has to write one.
- The database enforces the rest: the app cannot edit or delete the verdict log of real accounts, and an entry stays for 365 days. A demo verdict goes after its hour.
- The app has its own database user, `knownlogin_app`. It has no right to delete rows, change tables, add real users or analysts, or switch off that protection. It can only call three fixed database functions: one for expired demo data, one for old logins, and one that deletes a single account and stops after 10 in an hour. Only the migration step gets the owner's password.

## Normal mode

Demo mode invents the place and device. Normal mode uses the real connection, and only normal users can log in.

1. Download **IP to Country Lite** and **IP to ASN Lite** in MMDB format from [DB-IP](https://db-ip.com/db/lite.php). You accept their terms yourself. Save them as `data/ip/country.mmdb` and `data/ip/asn.mmdb`. Without them the API does not start. (IP geolocation by [DB-IP](https://db-ip.com), CC BY 4.0.)
2. Set `DEMO_MODE=false` in `.env` and run `docker compose up -d --wait` again.
3. Create users. There is no public sign-up, and the app itself cannot add real users. The authenticator secret is shown once:

```powershell
docker compose run --rm migrate python -m knownlogin_api.users NAME --analyst
```

They log in at http://localhost:8000. Analysts see all logins, and can unlock an account that five wrong codes have locked. A login lasts 30 minutes.

Users can download their data, delete their account and sign out everywhere. Analysts cannot delete themselves, because someone could give a false verdict and then erase who gave it. Only the owner can remove an analyst. The log then shows a random ID in place of the name:

```powershell
docker compose run --rm migrate python -m knownlogin_api.remove_analyst NAME
```

Behind your own proxy, use HTTPS, set `PUBLIC_ORIGIN` to the address people type, and `TRUSTED_PROXIES` to the proxy's network. On a laptop, Docker hides the real address, so country and network are unknown and never count as new.

## How it decides

- **Wrong password:** the same reply whether or not the account exists. It counts as a failure.
- **Below 45: allow. 45 or more: ask for a code.** Analysts always need a code.
- **Block:** only after 5 wrong codes in 15 minutes. New logins to that account are locked for 15 minutes, for the real user too, or until an analyst unlocks it. No score blocks anyone, because we never measured one.
- **The first login of a new account is allowed and marked "no history".** The rules have nothing to compare it with. A thief who logs in first is not caught.
- **Any other login without a history needs a code.** That is so when the old logins were deleted, when the only login was judged a takeover, and when nobody used the account in its first 30 days. The database remembers who has logged in before, so changing a setting does not reopen this.
- A login joins the user's trusted history only after it fully succeeds, including the code.
- When an analyst marks a login as "takeover", it leaves that history, and the user's sessions and waiting codes end. Correcting the verdict brings the login back, but not the sessions. Each change is logged with who, when and why. Analysts cannot judge or unlock their own account, so a service with one analyst cannot judge that analyst's logins.
- Limits per minute: 20 logins and 20 codes per address, 10 logins per name. A whole IPv6 network (/64) counts as one address, because one customer gets all of it. So someone can briefly keep a user out by trying their name again and again.
- The device comes from the browser's own User-Agent text, which a thief can fake.

## Privacy settings

The app has a page **Privacy** that says what is stored, why and for how long. It was designed with GDPR principles in mind. Details and open points are in [privacy.md](privacy.md).

| Setting in `.env` | Default | What it does |
|---|---|---|
| `LOGIN_RETENTION_DAYS` | 90 | Older logins are deleted. At least 30 |
| `LOG_RETENTION_DAYS` | 365 | Older entries of the analyst log are deleted. Never shorter than the logins |
| `ACCOUNT_DELETIONS_PER_HOUR` | 10 | The database refuses more |

They work after the next `docker compose up -d --wait`. Only the migration step can write them, so someone who takes over the app cannot change them.

## "What if?"

In an incident and on Model results you can try another cutoff. It shows whether that login would need a code, how many logins would be asked for one, and how many simulated attacks would be caught. It is a preview: the live cutoff stays at 45. The numbers are in `reports/cutoffs.json`, measured on train and validation data only, never on the test period. To make them again after stage 2, in about 15 seconds:

```powershell
.\.venv\Scripts\python.exe -m knownlogin.cutoffs
```

## The web app

React, TypeScript and Vite, served by the API from the same address. `web/package.json` lists every library. The browser may load files only from our own server and run no inline scripts. Passwords, codes and tokens are never stored or put in an address. The browser stores only the choice of light or dark mode. The font is [Geist](https://github.com/vercel/geist-font), under the SIL Open Font License (`web/public/assets/geist-license.txt`).

## The browser demo

The [live demo](https://sangamesh.is-a.dev/KnownLogin/) is a second build of the same pages. A small version of the server runs inside the page (`web/src/demo/`). It reads the same rules and cutoff from `models/live/`, and tests compare its points, reasons and decisions with the real API. Nothing is sent or saved, except the choice of light or dark mode. The sign-in code is invented in the page, so it protects nothing. The real checks are in the full app.

To run it on your computer, at http://localhost:8080/KnownLogin/:

```powershell
docker build --target pages -t knownlogin-pages .
docker run --rm -p 127.0.0.1:8080:8080 knownlogin-pages
```

## Update, stop and delete

**Updating from an older version?** Run `scripts\setup.ps1` once more before `docker compose up`. It adds the missing password to `.env` and changes nothing else. The database keeps all its data.

`docker compose down` stops everything. `docker compose down -v` also deletes the database. Do that if you create a new `.env`, because the old database keeps its old password.

## More about the tests

The commands are in the [README](../README.md#run-the-tests). Each kind of test uses its own empty database, never yours.

- **API tests:** five of them compare with the research dataset and are skipped without it. If you have run [stages 1 to 3](study.md), add `-v ./data/processed:/app/data/processed:ro` before the final `tests`.
- **Speed:** add `python scripts/measure_speed.py` after `tests`. The results are in [architecture](architecture.md#speed).
- **Browser tests:** demo mode, normal mode and the browser demo, in Chromium (laptop and phone size) and Firefox, with keyboard, accessibility and script-tag checks. 16 of them measure something that only Chrome can, so they are skipped in Firefox. The demo takes 500 visitors an hour, and one run needs about 300. Before a second run in the same hour, remove the test containers: `docker compose --profile web-test rm -sf api-web-test api-web-test-normal db-test redis-test`.
- **On GitHub:** the same tests run on every push and pull request, without the ones that need the dataset. The browser demo is published from `main`, and only after all tests and security scans have passed.
