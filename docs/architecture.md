# How KnownLogin is built

Everything here was read from the code on 27 December 2026. The same picture, with explanations, is in the app under **How it works**.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="diagrams/architecture-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="diagrams/architecture-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/architecture-dark.svg">
  <img src="diagrams/architecture-light.svg" alt="The browser talks only to the API. The API uses Redis and Postgres. Migrations prepare Postgres at each start. All but the browser run in Docker on one computer." width="800">
</picture>

| Part | What it does | What it stores |
|---|---|---|
| **Browser** (React) | Shows the pages. It decides nothing. | The theme ("light" or "dark"), and cookies that scripts cannot read |
| **API** (FastAPI) | Checks the password, adds up the points, decides, serves the web app | Only a small log of requests that names nobody. Its files are read-only |
| **Postgres** | Finds the earlier logins and runs the seven rules in one query | Users, login attempts, analyst log |
| **Redis** | Lets things expire on their own | Sessions, requests for a code, demo visitors, counts of tries. In memory only |
| **Migrations** (Alembic) | Creates the tables and sets the rights and limits at each start, then stops | Nothing |

## One login

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant R as Redis
    participant P as Postgres
    B->>A: Name and password
    A->>R: Count this try
    R-->>A: 20 per address and 10 per name in a minute are allowed
    A->>P: Read the password hash
    A->>A: Compare it with Argon2
    Note over A,P: A wrong password is saved, and the reply is the same for unknown names
    A->>P: Lock the user's row, read the history, run the seven rules
    P-->>A: The rules that fired
    A->>A: Add up the points
    alt The account is locked
        A->>P: Save the login as blocked
        A-->>B: Locked, try again later
    else 45 points or more, an analyst, or no history and not the first login of a new account
        A->>P: Save the login as waiting for a code
        A->>R: Keep the request for 5 minutes
        A-->>B: Ask for a 6-digit code
        B->>A: The code
        A->>P: Check the code, complete the login, add it to the history
        A->>R: Keep the session for 30 minutes
        A-->>B: Signed in
    else Fewer than 45 points
        A->>P: Save the login and add it to the history
        A->>R: Keep the session for 30 minutes
        A-->>B: Signed in
    end
```

Three exceptions to the limit of 45. The first login of a new account needs no code, because there is nothing to compare it with. Any other login without a history needs one: the account has logged in before (`has_logged_in`), or it is older than 30 days. So does an analyst.

From the lock of the user's row to the saved login, everything is one transaction. Two logins of the same user at the same moment are handled one after the other.

## Data tables

| Table | One row is | Worth knowing |
|---|---|---|
| `users` | an account | Password as an Argon2 hash. Authenticator secret encrypted with `TOTP_KEY`, which is not in the database. Raising `session_version` ends all sessions of a user. The database itself sets `has_logged_in` at the first completed login, and the app cannot change it |
| `login_attempts` | one try to log in | Place, device, points, rules that fired, decision, outcome and verdict. `trusted_at` is set only while the login counts as history |
| `analyst_log` | a verdict or an unlock | Who, when and why. The app cannot edit or delete it. Entries go after 365 days, and lose their link and note when the user is deleted |
| `limits` | the only row | How many days logins and log entries are kept, and how many accounts may be deleted in an hour. The app can only read it |
| `account_deletions` | the only row | The times of the last deletions, without names. The app cannot read or change it |

The demo and normal mode use the same tables, with a `demo` column. Demo users are deleted after an hour, with their logins and verdicts.

## Security boundaries

- **Browser and API.** Anything from a browser can be faked. In normal mode the country and network come from the connection. The device comes from the browser's own description, which a thief can copy. Changes need the right `Origin`, and most also a token against forged requests. Bodies above 10,000 bytes are refused.
- **API and data.** The API uses the database user `knownlogin_app`. It has no right to delete rows, change tables, add real users or analysts, or change a finished login beyond the listed columns. It can only call three fixed functions, for expired demo data, old logins and a single account ([decision 6](decisions/006-delete-through-functions.md)). The database itself refuses to remove a verdict, to change one without a log entry, or to let the app edit or delete the log.
- **Owner's password.** Only the migration step gets it.
- **Users and analysts.** Only analysts see other people's logins. In the demo, visitors see their own and the sample data.
- **Network.** Only the API has a port, and only on this computer (`127.0.0.1:8000`). The containers share one Docker network, so passwords keep them apart, not the network.
- **Container.** The API runs as a normal user, with a read-only disk, no Linux capabilities and no way to gain rights.

A thief who steals the code or takes over the user's device gets in. See the [threat model](threat-model.md).

## Logs

The API writes its own small log to the Docker volume `logs`: time, method, route name, status and duration. It has no IP address, no text from the address and no names. Once a minute it adds how many logins were refused and how many requests hit a limit. It keeps at most 10 files of 2 MB, and deletes a file two weeks after its last line. Errors show where they happened but not their message, and Postgres does not repeat rows or statements in its log.

```powershell
docker compose exec api tail -n 50 logs/requests.log
```

## When something fails

| What fails | What happens |
|---|---|
| Redis | The API answers "Not available now. Nobody was signed in." Existing sessions do not work until it is back |
| Redis restarts | All sessions and waiting codes are gone. People log in again |
| Postgres | The same answer. Waiting stops after 5 seconds for a connection or a lock, and 10 for a query |
| The API | Nobody can log in |
| `rules.json` was changed | The API does not start, because its hash no longer matches |
| The IP files are missing in normal mode | The API does not start |
| Country or network is unknown | It never counts as new, so a rule does not fire |
| The connection drops while Live logins is open | It says "Connection lost", shows how old the list is and takes the colours away. It says when the connection is back |
| An address does not exist | People get a page with a way back, and scripts get JSON. Both with status 404 |
| No code within 5 minutes | Nobody is signed in, and the login shows "Code never entered" |

## Speed

Measured on 27 December 2026 with `scripts/measure_speed.py`, after the last change to the database, on one laptop, with 301,110 saved logins:

| Earlier logins of the user | Scoring, median | Scoring, 95th percentile | Whole login, median | Whole login, 95th percentile |
|---|---|---|---|---|
| 10 | 0.2 ms | 0.3 ms | 45.6 ms | 49.5 ms |
| 100 | 0.2 ms | 0.4 ms | 45.4 ms | 48.8 ms |
| 1,000 | 0.7 ms | 0.9 ms | 45.8 ms | 49.7 ms |

Most of a login is the password check (median 38.0 ms), which is slow on purpose.

**Limits of these numbers.** One login at a time, 1,000 scorings and 200 logins per row. The test ran inside one process, so there is no network time. Postgres, Redis and other containers ran on the same laptop. They say nothing about many users at once.

### Loading the pages

Measured on 27 December 2026 with Lighthouse 13.9.1 and Chrome 159, without a window, on one laptop (Intel i7-14650HX, 24 GB). Each number is the median of three runs with an empty cache.

| Page | LCP, desktop | CLS, desktop | LCP, phone | CLS, phone |
|---|---|---|---|---|
| Try a login | 493 ms | 0.000 | 2,114 ms | 0.000 |
| How it works: Follow a login | 500 ms | 0.000 | 2,123 ms | 0.000 |
| How it works: The system | 497 ms | 0.000 | 2,120 ms | 0.000 |
| How it works: How we chose the rules | 491 ms | 0.000 | 2,111 ms | 0.000 |
| Live logins | 494 ms | 0.003 | 2,112 ms | 0.000 |
| An incident | 494 ms | 0.000 | 908 ms | 0.000 |
| Model results | 570 ms | 0.000 | 2,635 ms | 0.000 |
| Page not found | 249 ms | 0.000 | 909 ms | 0.000 |

Total blocking time was 0 ms for every page (median). The highest single run was 23 ms. For the incident on the phone, one of the three runs gave 2,487 ms.

LCP is when the largest text or picture is there, and CLS is how much the page jumps while it loads. Lighthouse calls an LCP up to 2,500 ms and a CLS up to 0.1 good. Model results on the phone is a little too slow for that.

The first measurement showed two problems, both fixed: the script was sent without compression (LCP on the phone up to 3,910 ms), and parts of the page moved while loading (CLS on the phone up to 0.855).

**Limits of these numbers.** The server ran on the same laptop. Lighthouse only calculated a slower network, and for the phone a processor four times slower. No real phone and no real users were measured.

## What would change at larger scale

**Not built.** These are ideas, and nothing here has been measured.

- Several copies of the API behind a load balancer. They keep nothing in memory between requests, but the cleaning job for demo data should then run only once.
- Postgres and Redis on their own machines, in networks of their own, with encrypted connections, backups and a second copy.
- A shorter history for very active users, because the query reads all their trusted logins.
- Alerts when Redis or Postgres fails, or when the share of logins that need a code changes suddenly.
- New points and a new limit from real data. The current ones come from synthesized data.

## Decisions

1. [Rules instead of machine learning](decisions/001-rules-over-ml.md)
2. [Postgres for the login history](decisions/002-postgres-for-history.md)
3. [Redis for sessions and requests for a code](decisions/003-redis-for-sessions.md)
4. [Cookies instead of tokens in the browser](decisions/004-cookies-over-tokens.md)
5. [An account locks only after wrong codes](decisions/005-lock-after-wrong-codes.md)
6. [Deleting only through fixed database functions](decisions/006-delete-through-functions.md)
