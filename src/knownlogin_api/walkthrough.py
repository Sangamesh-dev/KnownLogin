"""Run the five demo scenarios against the running API, then mark one as a takeover.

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

    def sign_in(scenario: str) -> tuple[int, str]:
        status, reply = visitor.call("/auth/login", {"name": me["user"], "password": me["password"],
                                                     "scenario": scenario})
        if "login_id" not in reply:
            raise SystemExit(f"{scenario}: refused ({status}). {reply}")
        if reply["status"] != "code_needed":
            return reply["login_id"], reply["status"]
        while True:   # a used code cannot be used again, so sometimes wait for the next one
            _, shown = visitor.call("/demo/codes")
            if shown["code"]:
                break
            print(f"  (waiting {shown['next_code_in']} seconds for a fresh code)")
            time.sleep(shown["next_code_in"])
        _, done = visitor.call("/auth/mfa", {"challenge_id": reply["challenge_id"], "code": shown["code"]})
        return reply["login_id"], f"code needed, then {done.get('status', done)}"

    wrong = 0
    for scenario, (score, decision) in EXPECTED.items():
        login_id, seen = sign_in(scenario)
        _, incident = visitor.call(f"/analyst/logins/{login_id}")
        good = (incident["score"], incident["decision"]) == (score, decision)
        wrong += not good
        print(f"{'OK   ' if good else 'WRONG'} {scenario}: score {incident['score']}, "
              f"{incident['decision']}. User saw: {seen}")
        for reason in incident["reasons"]:
            print(f"        +{reason['points']} {reason['text']}")

    before, _ = visitor.call("/auth/me")
    status, _ = visitor.call(f"/analyst/logins/{login_id}/verdict", {"verdict": "takeover", "note": "walkthrough"},
                             **{"X-CSRF-Token": me["csrf_token"]})
    after, _ = visitor.call("/auth/me")
    print(f"\nMarking the last login as a takeover: {status}. The user's session before: {before}, after: {after}")
    if wrong or (before, status, after) != (200, 200, 401):
        raise SystemExit("Some results are not as expected.")


if __name__ == "__main__":
    main()
