<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/knownlogin-logo-dark.svg">
    <img src="docs/brand/knownlogin-logo-light.svg" alt="KnownLogin" width="352" height="64">
  </picture>
</h1>

<p align="center">Catches stolen logins without annoying real users.</p>

When someone logs in with the right password, seven simple rules compare the login with how that user usually logs in. If too much is new, it asks for a code.

<!-- PLACEHOLDER: replace this line with the live address. -->
**Live demo:** *address not set yet*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/new-country-dark.svg">
  <img src="docs/diagrams/new-country-light.svg" alt="Animation: a login from Brazil has the right password, but all 40 earlier logins came from Norway. Three rules give 40, 15 and 10 points. Together 65, and from 45 KnownLogin asks for a code." width="800">
</picture>

**What we found:** XGBoost won on simulated attacks (58.1% against 32.8% on average for types A to C). It was trained on simulated attacks of types A and B, so it had seen their kind before. It also asked for a code more often, at 4.98% of logins against 4.21%. At the same rate as the rules it caught 56.1%. But the rules caught 9 of 16 takeovers that are labelled in the research data (9 of the 11 with login history), and XGBoost caught 4. We had set the decision rule before we saw this, so the rules stayed live. These cases are too few to prove that the rules are better. All data is synthesized or invented, and nothing here was tested on real users.

![An incident: a login from a new country, the rules that fired and what is usual for this user](docs/screenshots/investigation.png)

| | |
|---|---|
| ![A thief with a copied device gets in](docs/screenshots/missed-takeover.png) | ![Model results, with labelled takeovers first](docs/screenshots/model-results.png) |
| **It also shows what it misses.** This thief copied the device and got in. | **Labelled and simulated results are kept apart,** with intervals and limits. |
| ![Trying a cutoff of 70 on one login](docs/screenshots/what-if.png) | ![An account that an analyst can unlock](docs/screenshots/normal-unlock.png) |
| **What if?** previews another cutoff and changes nothing. | **Normal mode** has a real login page, a code step and account locks. |

The first page: [try a login](docs/screenshots/try-a-login.png). On a phone: [try a login](docs/screenshots/phone-try-a-login.png), [an incident](docs/screenshots/phone-investigation.png), [model results](docs/screenshots/phone-model-results.png). In normal mode: [login](docs/screenshots/normal-login.png), [code step](docs/screenshots/normal-code.png), [locked account](docs/screenshots/normal-locked.png). In dark mode: [try a login](docs/screenshots/dark-try-a-login.png), [an incident](docs/screenshots/dark-live-logins.png), [model results](docs/screenshots/dark-model-results.png).

The project was built in five stages: is the dataset good enough (1), rules against a Freeman-style score (2), two ML models and one final test (3), a login API (4) and this web app (5). In file names, reports and older documents, "week 1" to "week 5" are the names of these stages, not lengths of time.

## How it is built

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-dark.svg">
  <img src="docs/diagrams/architecture-light.svg" alt="The browser talks only to the API. The API uses Redis and Postgres. Migrations prepare Postgres at each start. All but the browser run in Docker on one computer." width="800">
</picture>

**How it works** in the app follows a login step by step, shows the system and explains how we chose the rules. [Architecture](docs/architecture.md) has the details: the login sequence, tables, security boundaries, failures, speed and the reasons behind six decisions.

## Run it

You need Docker Desktop. You do not need the dataset, Python or any account. The setup was tested on Windows only.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Demo   # once: random secrets in .env
```
```powershell
docker compose up -d --build --wait
```

Open http://localhost:8000. **Try a login** lets you be the user or the thief. **How it works** shows each step of a login. **Live logins** shows what the server saw. Click a login to investigate it and judge it. **Model results** shows what we measured, with labelled and simulated results kept apart.

Or try the five scenarios in the terminal (up to a minute, because a code from the authenticator works only once):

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

Tests, in their own empty database:

```powershell
docker compose --profile test run --rm --build tests
```

Five of those compare with the dataset and are skipped without it. If you have run stages 1 to 3, add `-v ./data/processed:/app/data/processed:ro` before the final `tests`. To measure the speed, add `python scripts/measure_speed.py` after it.

Tests of the web app in demo and normal mode, in Chromium (laptop and phone size) and Firefox, with keyboard, accessibility and script-tag checks:

```powershell
docker compose --profile web-test run --rm --build web-tests
```

**Updating from an older version?** Run `scripts\setup.ps1` once more before `docker compose up`. It adds the missing password to `.env` and changes nothing else. The database keeps all its data.

`docker compose down` stops everything. `docker compose down -v` also deletes the database. Do that if you create a new `.env`, because the old database keeps its old password.

### The demo

- Each visitor gets a temporary user with 40 invented earlier logins. After an hour it is deleted, with its logins and verdicts.
- Visitors see and judge only their own logins. The sample logins are the same for everyone and read-only.
- Internet providers have invented names. One click is enough for a verdict, because the note is already filled in. In normal mode an analyst has to write one.
- The database enforces the rest: nobody can change a verdict in the log of real accounts, and it stays for 365 days. A demo verdict goes after its hour.
- The app has its own database user, `knownlogin_app`. It has no right to delete rows, change tables, add real users or analysts, or switch off that protection. It can only call three fixed database functions: one for expired demo data, one for old logins, and one that deletes a single account and stops after 10 in an hour. Only the migration step gets the owner's password.

### "What if?"

In an incident and on Model results you can try another cutoff. It shows whether that login would need a code, how many logins would be asked for one, and how many simulated attacks would be caught. It is a preview: the live cutoff stays at 45. The numbers are in `reports/cutoffs.json`, measured on train and validation data only, never on the test period. To make them again after week 2, in about 15 seconds:

```powershell
.\.venv\Scripts\python.exe -m knownlogin.cutoffs
```

### The web app

React, TypeScript and Vite, served by the API from the same address. `web/package.json` lists every library. The browser may load files only from our own server and run no inline scripts. Passwords, codes and tokens are never stored or put in an address. The browser stores only the choice of light or dark mode. The font is [Geist](https://github.com/vercel/geist-font), under the SIL Open Font License (`web/public/assets/geist-license.txt`).

### Normal mode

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

### How it decides

- **Wrong password:** the same reply whether or not the account exists. It counts as a failure.
- **Below 45: allow. 45 or more: ask for a code.** Analysts always need a code.
- **Block:** only after 5 wrong codes in 15 minutes. New logins to that account are locked for 15 minutes, for the real user too, or until an analyst unlocks it. No score blocks anyone, because we never measured one.
- **The first login of a new account is allowed and marked "no history".** The rules have nothing to compare it with. A thief who logs in first is not caught.
- **Any other login without a history needs a code.** That is so when the old logins were deleted, when the only login was judged a takeover, and when nobody used the account in its first 30 days. The database remembers who has logged in before, so changing a setting does not reopen this.
- A login joins the user's trusted history only after it fully succeeds, including the code.
- When an analyst marks a login as "takeover", it leaves that history, and the user's sessions and waiting codes end. Correcting the verdict brings the login back, but not the sessions. Each change is logged with who, when and why. Analysts cannot judge or unlock their own account, so a service with one analyst cannot judge that analyst's logins.
- Limits per minute: 20 logins and 20 codes per address, 10 logins per name. A whole IPv6 network (/64) counts as one address, because one customer gets all of it. So someone can briefly keep a user out by trying their name again and again.
- The device comes from the browser's own User-Agent text, which a thief can fake.

### Privacy

The app has a page **Privacy** that says what is stored, why and for how long. It was designed with GDPR principles in mind. Details and open points are in [docs/privacy.md](docs/privacy.md).

| Setting in `.env` | Default | What it does |
|---|---|---|
| `LOGIN_RETENTION_DAYS` | 90 | Older logins are deleted. At least 30 |
| `LOG_RETENTION_DAYS` | 365 | Older entries of the analyst log are deleted. Never shorter than the logins |
| `ACCOUNT_DELETIONS_PER_HOUR` | 10 | The database refuses more |

They work after the next `docker compose up -d --wait`. Only the migration step can write them, so someone who takes over the app cannot change them.

### Where live differs from what we tested

The live rules and scores equal the offline code exactly, and a test proves it on random histories. But what goes in is different:

- **Only fully completed logins enter the history.** In the dataset, every successful login did.
- **Old logins are deleted after 90 days.** In our tests every earlier login counted, so we have no numbers for this.
- **Takeovers can be removed from the history.** In the dataset they stayed.
- **The live device parser is different.** On 100,000 train logins it agreed with the dataset on 91.6% of device types, 96.6% of systems and 62.7% of browsers (`scripts/check_device_parser.py`).
- Country and network come from DB-IP, not from the dataset's source.
- Rate limits stop many wrong passwords before they are counted.

**So our measured results may not carry over exactly.** They come from artificial data, and this API has never seen real users.

## Data

Login Data Set for Risk-Based Authentication, Zenodo record 6782156.
**The dataset is not included in this repository.** It has its own licence, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Download `rba-dataset.zip` yourself and put it in `data/raw/`.
Expected MD5: `cc1b1078b3929650e6c08678caffcc57`.

**The data is artificial.** It was synthesized from real login behaviour. The
authors call the feature values "totally artificial" and say not to use the
dataset in production systems. Results here show whether an approach is
plausible, not how it would perform on real accounts.

Please cite:

> Stephan Wiefling, Paul René Jørgensen, Sigurd Thunem, and Luigi Lo Iacono.
> Pump Up Password Security! Evaluating and Enhancing Risk-Based Authentication
> on a Real-World Large-Scale Online Service. ACM Transactions on Privacy and
> Security (2022). https://doi.org/10.1145/3546069

## Setup for stages 1 to 3 (Windows, PowerShell, Python 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Run stage 1

```powershell
.\.venv\Scripts\python.exe -m knownlogin.audit            # check MD5, convert to Parquet, audit
.\.venv\Scripts\python.exe -m knownlogin.audit --sample   # 1% of users, used by the tests
.\.venv\Scripts\python.exe -m knownlogin.split            # recount and check the frozen cutoffs
.\.venv\Scripts\python.exe -m knownlogin.features         # 12 features, train and validation only
.\.venv\Scripts\python.exe -m knownlogin.rules            # threshold and challenge rates
.\.venv\Scripts\python.exe -m pytest
```

The first step needs about 18 GB of free disk space for a short time. DuckDB is limited to 6 GB of memory.

## Run stage 2

Needs the stage 1 results above.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.simulate   # build simulated attacks and check them for fingerprints
.\.venv\Scripts\python.exe -m knownlogin.compare    # rules against the Freeman-style score
```

## Run stage 3

Needs the stage 1 and 2 results above. The test period has already been opened once, with commit `4118a22`. To repeat it, check out `1b36c78` first. On later commits the final test would rewrite `models/live/`, and the API would refuse to start.

```powershell
.\.venv\Scripts\python.exe -m knownlogin.tune               # 24 settings, validation only
.\.venv\Scripts\python.exe -m knownlogin.final --rehearse   # the final test code, on validation
.\.venv\Scripts\python.exe -m knownlogin.final --open-test  # the final test and the decision
.\.venv\Scripts\python.exe -m knownlogin.walkforward        # June to November, month by month
```

## Results so far

Stage 1 ended in **FIX**: the project continues, with limits on what it can claim.

Stage 2, on **simulated attacks in the validation period**: the Freeman-style score caught 40.0% on average over attack types A to C and the rules 33.6%, at a slightly lower challenge rate. Neither catches an attacker who copies the victim's country and device. This does not show how many real attackers would be caught.

Stage 3: **the rules stay live.** XGBoost caught more **simulated** attacks in the test period (58.1% on average over types A to C, against 32.8%, or 56.1% when it may ask for as many codes as the rules), but only 4 of the 16 **labelled** takeovers, against 9 for the rules. Of the 11 with login history, that is 4 and 9 of 11. The other five were first logins, which no method can compare with anything. This is too few to prove which is better in the real world. The live rules, with version, threshold and hash, are in `models/live/`.

- [Stage 1 report](reports/week1.md)
- [Stage 2 report](reports/week2.md)
- [Stage 3 report](reports/week3.md)
- [Threat model](docs/threat-model.md)
- [Architecture and decisions](docs/architecture.md)
- [Model card](MODEL_CARD.md) and [data card](DATA_CARD.md)
- [Privacy](docs/privacy.md) and [security](SECURITY.md)
- [Evaluation plan](docs/evaluation-plan.md)
- [Decision rule for ML](docs/decision-rule.md)

The approved cutoffs are frozen in `configs/split.json`, and a test fails if they change.

## Licence

The code is under the [MIT licence](LICENSE). The research dataset is not part of it (see [Data](#data)), and neither is the Geist font. The logos of React, FastAPI and Redis belong to their owners: see [credits](docs/brand/credits.md). The pictures above are drawn by `scripts/make_diagrams.py`.
