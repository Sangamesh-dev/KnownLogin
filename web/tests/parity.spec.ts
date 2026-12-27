// The browser demo must give the same points, reasons and decisions as the real API.
import { readFileSync } from "node:fs";
import type { APIRequestContext } from "@playwright/test";
import type { Incident, LoginRow, ScenarioName, Visitor } from "../src/api";
import { SAMPLES, SCENARIOS } from "../src/demo/people";
import { holds, type Past, RULES, score, type Seen } from "../src/demo/score";
import { browserServer } from "../src/demo/server";
import { expect, test } from "@playwright/test";

const names = Object.keys(SCENARIOS) as ScenarioName[];
const json = async <T>(answer: ReturnType<APIRequestContext["get"]>) => {
  const got = await answer;
  expect(got.ok(), `${got.url()} ${got.status()}`).toBe(true);
  return (await got.json()) as T;
};

/** The real API, asked the way the page asks it. */
async function realApi(request: APIRequestContext) {
  const headers = { Origin: "http://localhost:8000", "X-Forwarded-For": `10.252.${Math.floor(Math.random() * 250)}.${Math.floor(Math.random() * 250)}` };
  const post = <T>(path: string, data: object, more = {}) => json<T>(request.post(path, { data, headers: { ...headers, ...more } }));
  const me = await post<Visitor>("/demo/visitor", {});
  return {
    me,
    login: (scenario: ScenarioName) =>
      post<{ login_id: number; status: string }>("/auth/login", { name: me.user, password: me.password, scenario }),
    incident: (id: number) => json<Incident>(request.get(`/analyst/logins/${id}`, { headers })),
    judge: (id: number, verdict: string) =>
      post(`/analyst/logins/${id}/verdict`, { verdict, note: "Checked" }, { "X-CSRF-Token": me.csrf_token }),
    async logins(filters: Record<string, string>) {
      const rows: LoginRow[] = [];
      for (let before: number | null = 0; before !== null; ) {
        const query: string = new URLSearchParams({ ...filters, limit: "100", ...(before ? { before: String(before) } : {}) }).toString();
        const page: { logins: LoginRow[]; next_before: number | null } = await json(request.get(`/analyst/logins?${query}`, { headers }));
        rows.push(...page.logins);
        before = page.next_before;
      }
      return rows;
    },
  };
}

/** Everything the panel shows, without what must differ: numbers, names and exact times. */
function comparable(login: Incident) {
  const { id, user, user_id, at, completed_at, last_usual_login, wrong_passwords_before, features, log, ...same } = login;
  const seconds = (time: string | null) => (time === null ? null : Math.round((Date.parse(at) - Date.parse(time)) / 1000));
  // The real answer has a few fields that no page uses.
  for (const unused of ["rules_version", "trusted_at", "part_of_day_utc"]) delete (same as Record<string, unknown>)[unused];
  const { hours_since_last_success, ...measured } = features ?? {};
  return {
    ...same, measured,
    // Each has its own invented times of day, so these shares can differ a little.
    compared: { ...same.compared, part_of_day_utc: same.compared.part_of_day_utc.this_login },
    tries: [wrong_passwords_before.count, seconds(wrong_passwords_before.first), seconds(wrong_passwords_before.last)],
    finished: completed_at !== null,
    log: log.map(({ action, old_verdict, new_verdict, note, analyst }) => [action, old_verdict, new_verdict, note, analyst === `${user}-analyst`]),
  };
}
const fitting = (login: ReturnType<typeof comparable>) => ({ ...login, measured: { ...login.measured, hour_share: undefined } });

test("the browser scores every shared case like Postgres does", () => {
  const { at, cases } = JSON.parse(readFileSync(new URL("scoring-cases.json", import.meta.url), "utf8"));
  const now = Date.parse(at);
  const seen = ([ip, country, asn, device, os, browser]: any[]): Seen => ({ ip, country, asn, device, os, browser });
  expect(cases.length).toBeGreaterThan(70);
  for (const one of cases) {
    const history: Past[] = [
      ...one.trusted.map(([ago, ...was]: any[]) => ({ ...seen(was), trusted: now - ago, failed: null })),
      ...one.failed.map((ago: number) => ({ ...seen(Array(6).fill(null)), trusted: null, failed: now - ago })),
    ];
    expect(score(history, seen(one.login), now)).toEqual({ features: one.features, score: one.score, reasons: one.reasons });
  }
});

test("a rule that the browser cannot read stops it, instead of never firing", () => {
  const { features } = score([], { ip: null, country: null, asn: null, device: null, os: null, browser: null }, 0);
  for (const rule of RULES) expect(holds(rule.condition, features)).toBe(false);
  for (const wrong of ["new_ip <> 0", "NOT new_ip = 1", "new_ip = 1 or new_os = 1", "no_such_thing = 1"])
    expect(() => holds(wrong, features), wrong).toThrow("Cannot read this rule");
});

for (const scenario of names) {
  test(`${scenario}: the browser demo answers like the real API`, async ({ request }) => {
    const real = await realApi(request);
    const demo = browserServer();
    const visitor = await demo.newVisitor();
    for (const same of ["usual", "provider", "earlier_logins", "threshold"] as const) expect(visitor[same]).toEqual(real.me[same]);

    const answers = [await real.login(scenario), await demo.login(visitor, scenario)] as const;
    expect(answers[1].status).toBe(answers[0].status);
    const read = async () => [await real.incident(answers[0].login_id), await demo.incident(answers[1].login_id)] as const;
    const [a, b] = await read();
    expect([b.score, b.decision, b.outcome, b.reasons]).toEqual([a.score, a.decision, a.outcome, a.reasons]);
    expect(fitting(comparable(b))).toEqual(fitting(comparable(a)));

    for (const verdict of ["takeover", "real_user"] as const) {
      await real.judge(answers[0].login_id, verdict);
      await demo.judge(answers[1].login_id, verdict, "Checked", "");
      const [c, d] = await read();
      expect(fitting(comparable(d))).toEqual(fitting(comparable(c)));
    }
  });
}

test("the sample logins are the same people, decisions and reasons", async ({ request }) => {
  const real = await realApi(request);
  const demo = browserServer();
  const visitor = await demo.newVisitor();
  for (const { name, usual } of SAMPLES) {
    const filters = { user: name, starting: "false" };
    const theirs = await real.logins(filters);
    const ours = (await demo.logins(filters)).logins;
    const seen = (row: LoginRow) => [row.ip, row.country, row.asn, row.device, row.os, row.browser];
    expect(ours.map(seen)).toEqual(theirs.map(seen));

    const history = await real.logins({ user: name, starting: "true" });
    expect(history).toHaveLength(24);
    expect(new Set(history.map((row) => String(seen(row))))).toEqual(new Set([String(Object.values(usual))]));
    const past: Past[] = history.map((row) => ({ ...row, trusted: Date.parse(row.at), failed: null }));
    for (const [index, row] of [...theirs.entries()].reverse()) {
      const [a, b] = [await real.incident(row.id), await demo.incident(ours[index]!.id)];
      expect([b.decision, b.outcome === "code_expired" ? "waiting_for_code" : b.outcome, b.sample, b.read_only]).toEqual(
        [a.decision, a.outcome === "code_expired" ? "waiting_for_code" : a.outcome, true, true]);
      // The hour depends on when the samples were made, so this one rule is compared below, on the real history.
      const rules = (login: Incident) => login.reasons.filter((reason) => reason.code !== "UNUSUAL_HOUR");
      expect(rules(b)).toEqual(rules(a));
      if (a.score !== null) {
        const again = score(past, row, Date.parse(row.at));
        expect([again.score, again.reasons]).toEqual([a.score, a.reasons.map((reason) => reason.code)]);
      }
      past.push({ ...row, trusted: a.completed_at && Date.parse(a.completed_at), failed: row.outcome === "wrong_password" ? Date.parse(row.at) : null });
    }
  }
  expect((await demo.logins({ user: visitor.user, starting: "true" })).logins).toHaveLength(40);
});

test("codes: once only, five minutes, and five wrong ones lock for 15 minutes", async () => {
  let time = Date.parse("2026-12-27T12:00:00Z");
  const demo = browserServer(() => time);
  const visitor = await demo.newVisitor();
  const ask = async () => (await demo.login(visitor, "new_country_known_device")) as { login_id: number; challenge_id: string };
  const outcome = async (id: number) => (await demo.incident(id)).outcome;

  const first = await ask();
  const { code } = await demo.demoCode();
  await demo.enterCode(first.challenge_id, code!);
  expect(await outcome(first.login_id)).toBe("succeeded");
  expect((await demo.demoCode()).code).toBeNull();
  const second = await ask();
  await expect(demo.enterCode(second.challenge_id, code!)).rejects.toMatchObject({ status: 401 });

  time += 5 * 60_000;
  expect(await outcome(second.login_id)).toBe("code_expired");
  await expect(demo.enterCode(second.challenge_id, (await demo.demoCode()).code!)).rejects.toMatchObject({ status: 401 });

  time += 15 * 60_000;
  const third = await ask();
  const wrong = (await demo.demoCode()).code === "000000" ? "000001" : "000000";
  for (const status of [401, 401, 401, 401, 403])
    await expect(demo.enterCode(third.challenge_id, wrong)).rejects.toMatchObject({ status });
  expect(await outcome(third.login_id)).toBe("blocked");
  await expect(ask()).rejects.toMatchObject({ status: 403 });
  time += 15 * 60_000;
  const fourth = await ask();
  await demo.judge(fourth.login_id, "takeover", "Not them", "");
  expect(await outcome(fourth.login_id)).toBe("code_expired");
});
