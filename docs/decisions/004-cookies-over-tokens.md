# 4. Cookies instead of tokens in the browser

**Status:** accepted in stage 4, December 2026

**Choice:** A session is a random token in a cookie. Scripts cannot read it (`HttpOnly`), it is sent only over a secure connection (`Secure`; browsers make an exception for localhost), and only from our own site (`SameSite=Strict`). Nothing secret is in localStorage.

**Reason:** A script that sneaks into the page could read localStorage, but not this cookie. The server can also end a session at once, for example when an analyst marks a login as a takeover. A signed token (JWT) would stay valid until it runs out.

**Downside:** Browsers send cookies on their own, so we need protection against forged requests: an `Origin` check and an extra token. Each request looks up the session in Redis and the user in Postgres.

**When to change it:** When other programs or a phone app need to use the API. They would get tokens of their own, and the web app would keep its cookie.
