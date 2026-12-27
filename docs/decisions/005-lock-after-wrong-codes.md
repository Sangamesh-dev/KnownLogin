# 5. An account locks only after wrong codes

**Status:** accepted in stage 4, December 2026

**Choice:** Five wrong codes within 15 minutes lock the account for 15 minutes, or until an analyst unlocks it. Points never lock an account.

**Reason:** We never measured how many real users a lock by score would keep out. Whoever reaches the code already has the right password, so repeated wrong codes are a clearer sign than a new country. Six digits are also easy to guess without a limit.

**Downside:** A thief with the password can lock the real user out for 15 minutes, again and again. Even a very high score still only asks for a code.

**When to change it:** When real data shows a score that almost no real user reaches. Or, against lockouts, let the user open the account again themselves.
