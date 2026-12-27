# 6. Deleting only through fixed database functions

**Status:** accepted after stage 5, December 2026

**Choice:** The app still has no right to delete rows. It may call `delete_account()` for one account, `delete_old_logins()` for logins and log entries past their time, and `delete_expired_demo()`. The functions belong to the database owner. Their limits are in a table that only the migration step writes: 90 days for logins, 365 days for the analyst log, 10 deleted accounts in an hour. Analysts cannot delete themselves. The owner removes them with a command, and the log keeps one random ID for each.

**Reason:** People must be able to leave, and old logins should not stay for ever. But someone who takes over the app must not be able to wipe it, or erase a verdict. A limit inside the function holds even when the app itself is hacked. A limit in the app would not.

**Also considered:** A right to delete rows is simpler, but then one mistake can empty a table. A separate clean-up program with its own database user would keep the app out of it, but it is one more thing to run, and deleting an account would have to wait for it.

**Downside:** Someone who takes over the app can still delete 10 accounts an hour. On a busy day, real users may have to wait an hour to delete theirs. After 90 days the rules forget, so real users get more questions.

**When to change it:** When more than 10 people an hour really want to leave, or when real data shows how long a history has to be.
