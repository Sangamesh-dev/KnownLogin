<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/knownlogin-logo-dark.svg">
    <img src="docs/brand/knownlogin-logo-light.svg" alt="KnownLogin" width="352" height="64">
  </picture>
</h1>

<p align="center"><b>A stolen password shouldn't be enough.</b></p>

<p align="center">
  <a href="https://sangamesh.is-a.dev/KnownLogin/"><b>Live demo</b></a> &nbsp;|&nbsp;
  <a href="#how-it-scores-a-login">How it works</a> &nbsp;|&nbsp;
  <a href="#why-the-simple-rules-stayed">Results</a> &nbsp;|&nbsp;
  <a href="#run-it">Run it</a> &nbsp;|&nbsp;
  <a href="#security-and-privacy">Security</a>
</p>

<p align="center">The live demo runs only in your browser, with invented people and the real rules. The full app adds the server, accounts and real codes.</p>

KnownLogin compares each login with how that person usually logs in, and asks for a 6-digit code when too much is new. It is a demo for people who build or protect login systems and want to see how such a check works, and what it misses.

<table align="center">
  <tr>
    <td align="center"><b>22.7M</b><br>synthesized login records</td>
    <td align="center"><b>4</b><br>detection methods compared</td>
    <td align="center"><b>7</b><br>rules live</td>
  </tr>
</table>

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/diagrams/new-country-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/diagrams/new-country-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/new-country-dark.svg">
  <img src="docs/diagrams/new-country-light.svg" alt="Animation in seven steps: a login from Brazil has the right password, but all 40 earlier logins came from Norway. Three rules give 40, 15 and 10 points. Together 65, and from 45 KnownLogin asks for a code." width="800">
</picture>
</p>

**Watch it in 28 seconds**

https://github.com/user-attachments/assets/3fd91a93-b30c-4123-9267-8b6f6f9c6ac2

## How it scores a login

The password is checked first. Then seven rules look for things that are new for this person, and each one that fires adds points.

| Rule | Points | Login from Brazil |
|---|---:|---:|
| New country | 40 | **40** |
| Many wrong passwords just before | 25 | |
| New kind of device | 20 | |
| New internet provider | 15 | **15** |
| New operating system or browser | 15 | |
| New IP address | 10 | **10** |
| Unusual time of day | 5 | |
| **Total** | | **65** |

**From 45 points, KnownLogin asks for a code.** Here 40 + 15 + 10 = 65, so it asks.

A score never blocks a login. An account locks for 15 minutes only after five wrong codes. A few cases do not depend on points, such as the first login of a new account: see [how it decides](docs/guide.md#how-it-decides).

## Why the simple rules stayed

XGBoost, a machine learning model, looked much better on simulated attacks. On the takeovers that are labelled in the research data, the rules caught more.

| Final test | Rules (live) | XGBoost |
|---|---:|---:|
| **Simulated attacks** caught, average of types A to C | 32.8% | **58.1%** |
| The same, at the same number of codes | 32.8% | **56.1%** |
| **Labelled takeovers** caught | **9 of 16** | 4 of 16 |
| Only those with login history | **9 of 11** | 4 of 11 |
| Successful logins that were asked for a code | 4.21% | 4.98% |

This condition of the [decision rule](docs/decision-rule.md) was written before any attack was simulated: an ML model had to catch at least as many labelled takeovers as the rules. Other conditions were added later, but before the final test. The final test was opened once, XGBoost did not pass, and the rules stayed.

Please read these numbers with care:

- **16 takeovers are too few to prove which method is better.**
- XGBoost was trained on simulated attacks of types A and B, two of the three types in the average.
- The final test used 4.5M of the 22.7M records. The others were for training and for choosing the settings.
- All of the data is synthesized. Nothing here was tested on real users.

<details>
<summary><b>All four methods, with 95% intervals</b></summary>

**Labelled takeovers, final test**

| Caught | Rules (live) | Freeman | Isolation Forest | XGBoost |
|---|---|---|---|---|
| With login history | 9 of 11 (52 to 95%) | 4 of 11 (15 to 65%) | 10 of 11 (62 to 98%) | 4 of 11 (15 to 65%) |
| All | 9 of 16 (33 to 77%) | 4 of 16 (10 to 49%) | 10 of 16 (39 to 82%) | 4 of 16 (10 to 49%) |

**Simulated attacks, final test**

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
- **D:** a replay of an earlier login, as a control

Isolation Forest caught one labelled takeover more than the rules. But it asked for a code at 9.6% of logins, almost twice the limit of 5%. XGBoost had been chosen over it before the final test.

"Freeman" is a score based on a [2016 paper](reports/week2.md), not a copy of it. More in the [model card](MODEL_CARD.md) and [the study](docs/study.md).

</details>

## What it misses

- **A thief in the same country who copied the device gets in.** The rules caught 0.4% of these simulated attacks. XGBoost caught 0.8%.
- **The first login of a new account needs no code.** There is nothing to compare it with. This was the case for 5 of the 16 labelled takeovers.
- **A thief who also gets the code gets in.**
- **Live results may differ from the test.** The app sees other data than the study did: see [the differences](docs/study.md#where-live-differs-from-what-we-tested).

## Features

- Five example logins to try, as the real user or as a thief
- An incident page with the rules that fired and what is usual for this person
- Verdicts by an analyst, in a log that the app cannot edit or delete
- An animated page that follows a login step by step
- A "What if?" preview for another cutoff
- Results with intervals, and labelled and simulated attacks kept apart
- A normal mode with real accounts, authenticator codes and locks
- Light and dark mode, for laptop and phone

![An incident: a login from Brazil with 65 points, the three rules that fired, and what is usual for this person](docs/screenshots/investigation.png)

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/dark-how-it-works.png">
  <img src="docs/screenshots/how-it-works.png" alt="The page How it works at step 5 of 9: three of the seven rules fire, and each one adds points">
</picture>
</p>

<details>
<summary><b>More pictures</b></summary>

**Try a login**

![Try a login: the login from Brazil needs a code, with the question "Was this you?"](docs/screenshots/try-a-login.png)

**Model results**

![Model results, with the labelled takeovers first and their 95% intervals](docs/screenshots/model-results.png)

**On a phone**

<img src="docs/screenshots/phone-try-a-login.png" alt="The question Was this you? on a phone" width="300">

</details>

## Architecture

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/diagrams/architecture-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-dark.svg">
  <img src="docs/diagrams/architecture-light.svg" alt="The browser talks only to the API. The API uses Redis and Postgres. Migrations prepare Postgres at each start. All but the browser run in Docker on one computer." width="800">
</picture>
</p>

| Part | Tools |
|---|---|
| Web app | React, TypeScript, Vite |
| API | Python, FastAPI |
| Data | Postgres, Redis, Alembic |
| Study | DuckDB, XGBoost, scikit-learn |
| Tests | pytest, Playwright |
| Runs in | Docker Compose |

## Run it

You need [Git](https://git-scm.com/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/). You do not need the dataset, Python or an account. **Tested on Windows only.**

In PowerShell:

```powershell
git clone https://github.com/Sangamesh-dev/KnownLogin.git
cd KnownLogin
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Demo
docker compose up -d --build --wait
```

Then open **http://localhost:8000** and start with **Try a login**.

The third line writes random secrets to `.env`, once. To stop the app, run `docker compose down`.

[Using KnownLogin](docs/guide.md) explains normal mode, all settings and how to update.

## Run the tests

| Tests | Number | What they check |
|---|---:|---|
| API | 395 | Logins, codes, locks, rights, privacy, scoring |
| Browser | 585 | The web app and the live demo in Chromium and Firefox, and at phone size |
| Offline | 187 | The study, saved results, diagrams, and the numbers on this page |

```powershell
docker compose --profile test run --rm --build tests
docker compose --profile web-test run --rm --build web-tests
```

<details>
<summary><b>Offline tests, and tests that need the dataset</b></summary>

The offline tests need Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

5 API tests and 6 offline tests need the research dataset. Without it, they are skipped. See [the study](docs/study.md#data) to get it, and [more about the tests](docs/guide.md#more-about-the-tests).

</details>

## Security and privacy

This is a demo by one person. Please do not use it to protect real accounts.

- The app cannot edit or delete the verdict log. It has no right to delete rows, only to call fixed database functions that remove old data or one account. Their limits hold even if someone takes over the app.
- Passwords are stored as Argon2 hashes. Sessions are in cookies that scripts cannot read.
- Logins are deleted after 90 days. People can download their data and delete their account.
- The app was designed with GDPR principles in mind.
- Security was self-reviewed, with the OWASP ASVS as a checklist. Nobody else has checked it.

[Security and known limits](SECURITY.md) | [Threat model](docs/threat-model.md) | [Privacy](docs/privacy.md)

## Read more

| | |
|---|---|
| [Using KnownLogin](docs/guide.md) | Normal mode, settings, how it decides |
| [Architecture](docs/architecture.md) | One login in detail, tables, failures, speed |
| [Decision records](docs/architecture.md#decisions) | Six choices, their reasons and downsides |
| [Threat model](docs/threat-model.md) | Who attacks, and what the rules can see |
| [The study](docs/study.md) | The dataset, and how to repeat the results |
| [Model card](MODEL_CARD.md) and [data card](DATA_CARD.md) | Methods, results, limits and possible bias |
| Reports | [The data](reports/week1.md), [rules against Freeman](reports/week2.md), [machine learning and the final test](reports/week3.md) |
| [Changelog](CHANGELOG.md) | What each version contains |

## About

Built by **Sangamesh Dandin**: [GitHub](https://github.com/Sangamesh-dev) and [portfolio](https://sangamesh.is-a.dev/).

**Licence.** The code is under the [MIT licence](LICENSE). The dataset, the logos and the font are not.

**Dataset.** [Login Data Set for Risk-Based Authentication](https://doi.org/10.5281/zenodo.6782156), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is not in this repository. Please cite: Stephan Wiefling, Paul René Jørgensen, Sigurd Thunem and Luigi Lo Iacono, [Pump Up Password Security!](https://doi.org/10.1145/3546069), ACM Transactions on Privacy and Security, 2022.

**Logos and font.** The logos of React, FastAPI and Redis belong to their owners: see [credits](docs/brand/credits.md). The font is [Geist](https://github.com/vercel/geist-font), under the SIL Open Font License.
