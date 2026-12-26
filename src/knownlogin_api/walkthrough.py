"""Run the five demo scenarios against the running API, then look at them as the demo analyst.

    docker compose exec api python -m knownlogin_api.walkthrough
"""

import json
import os
import time
import urllib.error
import urllib.request
from http.cookies import SimpleCookie

URL = "http://127.0.0.1:8000"
EXPECTED = {"usual": (0, "allow"), "new_country_known_device": (65, "challenge"),
            "new_device_at_home": (35, "allow"), "copied_device": (25, "allow"),
            "password_guessing_then_copied_device": (50, "challenge")}


class Browser:
    """Keeps cookies itself: Python's own cookie jar does not treat localhost as secure."""

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}

    def call(self, path: str, body: dict | None = None, **headers: str) -> tuple[int, dict]:
        """A GET, or a POST if there is a body."""
        request = urllib.request.Request(
            URL + path, None if body is None else json.dumps(body).encode(), {
                "Origin": os.environ["PUBLIC_ORIGIN"], "Content-Type": "application/json",
                "Cookie": "; ".join(f"{name}={value}" for name, value in self.cookies.items())} | headers)
        try:
            reply = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as error:
            reply = error
        with reply:
            for line in reply.headers.get_all("Set-Cookie", []):
                self.cookies |= {name: cookie.value for name, cookie in SimpleCookie(line).items()}
            return reply.status, json.loads(reply.read() or b"{}")


def main() -> None:
    visitor = Browser()
    status, me = visitor.call("/demo/visitor", {})
    if status != 200:
        raise SystemExit(f"No demo visitor ({status}). Is DEMO_MODE=true in .env? {me}")
    print(f"Your temporary user is {me['user']}, with 40 invented earlier logins.\n")

    def sign_in(browser: Browser, name: str, scenario: str) -> str:
        status, reply = browser.call("/auth/login", {"name": name, "password": me["password"],
                                                     "scenario": scenario})
        if reply.get("status") != "code_needed":
            return reply.get("status", f"refused ({status})")
        while True:   # a used code cannot be used again, so sometimes wait for the next one
            _, shown = visitor.call("/demo/codes")
            [code] = [c["code"] for c in shown["codes"] if c["name"] == name]
            if code:
                break
            print(f"  (waiting {shown['next_code_in']} seconds for a fresh code)")
            time.sleep(shown["next_code_in"])
        _, done = browser.call("/auth/mfa", {"challenge_id": reply["challenge_id"], "code": code})
        return f"code needed, then {done.get('status', done)}"

    results = {scenario: sign_in(visitor, me["user"], scenario) for scenario in EXPECTED}

    analyst = Browser()
    print(f"\nSigning in as the read-only analyst {me['analyst']}: "
          f"{sign_in(analyst, me['analyst'], 'usual')}\n")
    wrong = 0
    for scenario, (score, decision) in EXPECTED.items():
        _, found = analyst.call(f"/analyst/logins?user={me['user']}&outcome=succeeded&min_score=0&limit=100")
        login = next(row for row in found["logins"] if row["scenario"] == scenario)
        _, incident = analyst.call(f"/analyst/logins/{login['id']}")
        good = (incident["score"], incident["decision"]) == (score, decision)
        wrong += not good
        print(f"{'OK   ' if good else 'WRONG'} {scenario}: score {incident['score']}, "
              f"{incident['decision']}. User saw: {results[scenario]}")
        for reason in incident["reasons"]:
            print(f"        +{reason['points']} {reason['text']}")
    _, me_analyst = analyst.call("/auth/me")
    status, reply = analyst.call(f"/analyst/logins/{login['id']}/verdict",
                                 {"verdict": "takeover", "note": "try"},
                                 **{"X-CSRF-Token": me_analyst["csrf_token"]})
    print(f"\nThe demo analyst tries to change something: {status} {reply['detail']}")
    if wrong or status != 403:
        raise SystemExit("Some results are not as expected.")


if __name__ == "__main__":
    main()
