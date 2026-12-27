# 2. Postgres for the login history

**Status:** accepted in stage 4, December 2026

**Choice:** All logins are kept in Postgres, and the seven rules run there as one query.

**Reason:** Users, logins and verdicts belong together, and a login must be scored and saved in one transaction. The query uses the same conditions as our offline study, so a test can compare both. Postgres can also stop the app from editing or deleting the verdict log, whatever the API does.

**Downside:** Every login reads all trusted logins of that user, so it gets slower for very active users. If Postgres is down, nobody can log in.

**When to change it:** When scoring becomes too slow for users with a long history. First limit how far back the rules look, then think about a summary per user.
