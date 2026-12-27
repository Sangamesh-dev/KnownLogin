# 3. Redis for sessions and requests for a code

**Status:** accepted in stage 4, December 2026

**Choice:** Sessions, requests for a code and counts of tries are kept in Redis, in memory only.

**Reason:** All of them must end on their own, and Redis deletes them when their time is up. Counting tries is one safe step, even when many requests come at once. Only hashes of the secret tokens are stored, so a copy of Redis does not let anyone in.

**Downside:** It is one more service that can fail, and a restart signs everybody out. The counts of wrong codes are in Postgres, so a restart does not reset them.

**When to change it:** When signing everybody out at a restart is no longer acceptable. Then turn on saving to disk, or use a second copy.
