// The browser demo on GitHub Pages has no server. This file takes the place of ../server.ts there and answers the pages
// itself. Everything is invented, stays in memory and is gone after a reload.
import cutoffs from "../../../reports/cutoffs.json" with { type: "json" };
import week3 from "../../../reports/week3_results.json" with { type: "json" };
import { ApiError, type Cutoffs, type Field, type Incident, type LoginRow, type Outcome, type ScenarioName, type Verdict, type Visitor, type Week3 } from "../api";
import type { api as realApi } from "../server";
import { PROVIDERS, SAMPLES, SCENARIOS, USUAL } from "./people";
import { type Features, HOUR, type Past, quarter, RULES, score, type Seen, THRESHOLD } from "./score";

const MINUTE = 60_000;
const DAY = 24 * HOUR;
const CODE_STEP = 30_000;
const CODE_LIFE = 5 * MINUTE;
const LOCK = 15 * MINUTE;
const MAX_WRONG_CODES = 5;
const HISTORY_LOGINS = 40;
const DAY_PARTS = ["00:00-06:00", "06:00-12:00", "12:00-18:00", "18:00-24:00"];

interface Person {
  id: number;
  name: string;
  sample: boolean;
  lockedUntil: number;
  wrongCodes: number[]; // when
  lastCode: number; // the newest 30-second step whose code was used
}

interface Row extends Past {
  id: number;
  at: number;
  person: Person;
  decision: LoginRow["decision"];
  outcome: Outcome;
  scored?: { features: Features; score: number; reasons: string[] };
  completed: number | null;
  scenario: ScenarioName | null;
  verdict: Verdict | null;
  log: { at: number; old: Verdict | null; new: Verdict; note: string }[];
}

/** Invented, and shown on the page. A real code needs a secret that only the server and the phone know. */
const codeOf = (step: number) => String(((step % 1_000_000) * 387_421) % 1_000_000).padStart(6, "0");
const iso = (at: number | null) => (at === null ? null : new Date(at).toISOString());

export function browserServer(now: () => number = Date.now) {
  let rows: Row[] = [];
  let me: Person;
  let lastId = 0;
  let people = 0;

  const newPerson = (name: string, sample: boolean): Person => ({
    id: ++people, name, sample, lockedUntil: 0, wrongCodes: [], lastCode: 0,
  });

  function add(person: Person, at: number, seen: Seen, decision: Row["decision"], outcome: Outcome, more: Partial<Row> = {}) {
    const done = outcome === "succeeded" ? at : null;
    const row: Row = {
      ...seen, id: ++lastId, at, person, decision, outcome, completed: done, trusted: done,
      failed: outcome === "wrong_password" ? at : null, scenario: null, verdict: null, log: [], ...more,
    };
    rows.push(row);
    return row;
  }

  const of = (person: Person) => rows.filter((row) => row.person === person);

  /** Usual logins, which have no score. About `every` hours apart, but never exactly. */
  function addHistory(person: Person, usual: Seen, until: number, every: number, logins: number) {
    for (let n = 1; n <= logins; n++)
      add(person, until - n * every * HOUR - ((n * 1637) % 3000) * 1000, usual, "allow", "succeeded");
  }

  function addSamples() {
    for (const { name, usual, every, last, odd } of SAMPLES) {
      const person = newPerson(name, true);
      addHistory(person, usual, now() - 3 * DAY, every, 24);
      const recent = [0, 1, 2].map((n): (typeof odd)[number] => [every * n + last + n * 0.3, {}, "succeeded"]);
      for (const [ago, change, end] of [...recent, ...odd].sort((a, b) => b[0] - a[0])) {
        const at = now() - Math.round(ago * HOUR);
        const seen = { ...usual, ...change };
        if (end === "wrong_password") {
          add(person, at, seen, "reject", end);
          continue;
        }
        const scored = score(of(person), seen, at);
        const asked = scored.score >= THRESHOLD;
        const done = asked ? (end === "succeeded" ? at + 40_000 : null) : at;
        add(person, at, seen, asked ? "challenge" : "allow", asked ? end : "succeeded", { scored, completed: done, trusted: done });
      }
    }
  }

  /** The table keeps "waiting_for_code". The code itself ends: after five minutes, by a lock or by a takeover verdict. */
  function outcomeOf(row: Row): Outcome {
    const ended =
      row.at <= now() - CODE_LIFE ||
      row.person.lockedUntil > now() ||
      of(row.person).some((other) => other.log.some((entry) => entry.new === "takeover" && entry.at >= row.at));
    return row.outcome === "waiting_for_code" && ended ? "code_expired" : row.outcome;
  }

  const listed = (row: Row): LoginRow => ({
    id: row.id, at: iso(row.at)!, user: row.person.name, ip: row.ip, country: row.country, asn: row.asn,
    device: row.device, os: row.os, browser: row.browser, score: row.scored?.score ?? null, decision: row.decision,
    outcome: outcomeOf(row), no_history: row.scored ? row.scored.features.no_history === 1 : null,
    verdict: row.verdict, scenario: row.scenario, sample: row.person.sample,
  });

  function find(id: number) {
    const row = rows.find((one) => one.id === id);
    if (!row) throw new ApiError(404, 0);
    return row;
  }

  /** This login beside the person's most common values, from logins trusted before it. */
  function compare(row: Row, earlier: Row[]): Incident["compared"] {
    const most = (of: (one: Row) => string | number | null, limit: number) => {
      const counts = new Map<string | number, number>();
      for (const value of earlier.map(of)) if (value !== null) counts.set(value, (counts.get(value) ?? 0) + 1);
      const all = [...counts.values()].reduce((sum, count) => sum + count, 0);
      return [...counts]
        .sort(([a, m], [b, n]) => n - m || (a < b ? -1 : 1))
        .slice(0, limit)
        .map(([value, count]) => ({ value, share: Math.round((1000 * count) / all) / 1000 }));
    };
    const field = (name: Exclude<Field, "part_of_day_utc">) => ({ this_login: row[name], usual: most((one) => one[name], 3) });
    return {
      ip: field("ip"), country: field("country"), asn: field("asn"), device: field("device"), os: field("os"),
      browser: field("browser"),
      part_of_day_utc: { this_login: DAY_PARTS[quarter(row.at)]!, usual: most((one) => DAY_PARTS[quarter(one.trusted!)]!, 4) },
    };
  }

  function incident(id: number): Incident {
    const row = find(id);
    const own = of(row.person);
    const earlier = own.filter((one) => one.trusted !== null && one.trusted < row.at);
    const compared = compare(row, earlier);
    // Wrong passwords since the last time the right one was entered, whatever happened next.
    const lastRight = Math.max(0, ...own.filter((one) => one.id < id && one.outcome !== "wrong_password").map((one) => one.id));
    const tries = own.filter((one) => one.outcome === "wrong_password" && one.id < id && one.id > lastRight).map((one) => one.at);
    const networks = [row.asn, ...compared.asn.usual.map((one) => one.value as number)];
    return {
      ...listed(row),
      user_id: row.person.id,
      role: "user",
      locked_until: row.person.lockedUntil > now() ? iso(row.person.lockedUntil) : null,
      reasons: RULES.filter((rule) => row.scored?.reasons.includes(rule.code)).map(({ code, weight, text }) => ({ code, points: weight, text })),
      threshold: THRESHOLD,
      features: row.scored?.features ?? null,
      completed_at: iso(row.completed),
      earlier_logins: earlier.length,
      last_usual_login: earlier.length ? iso(Math.max(...earlier.map((one) => one.trusted!))) : null,
      wrong_passwords_before: {
        count: tries.length,
        first: tries.length ? iso(Math.min(...tries)) : null,
        last: tries.length ? iso(Math.max(...tries)) : null,
      },
      compared,
      providers: Object.fromEntries(networks.flatMap((asn) => (asn !== null && PROVIDERS[asn] ? [[asn, PROVIDERS[asn]]] : []))),
      read_only: row.scenario === null,
      own: false,
      log: row.log.map((entry) => ({
        at: iso(entry.at)!, analyst: `${me.name}-analyst`, action: "verdict", old_verdict: entry.old, new_verdict: entry.new, note: entry.note,
      })),
    };
  }

  function newVisitor(): Visitor {
    rows = rows.filter((row) => row.person.sample);
    if (!rows.length) addSamples();
    me = newPerson(`demo-${now().toString(16).slice(-8)}`, false);
    addHistory(me, USUAL, now(), 6, HISTORY_LOGINS);
    return {
      user: me.name, password: "", csrf_token: "", expires_at: "", usual: USUAL, provider: PROVIDERS[USUAL.asn]!,
      earlier_logins: HISTORY_LOGINS, threshold: THRESHOLD,
    };
  }

  function login(scenario: ScenarioName) {
    const at = now();
    const { seen, wrongPasswords = 0 } = SCENARIOS[scenario];
    // Back to the starting history. Older attempts stay visible, but no longer count.
    for (const row of of(me)) if (row.scenario) row.trusted = row.failed = null;
    for (let n = 1; n <= wrongPasswords; n++)
      add(me, at - (n * 41 + ((n * n) % 5) * 7) * 1000, seen, "reject", "wrong_password", { scenario });
    const scored = score(of(me), seen, at);
    if (me.lockedUntil > at) {
      add(me, at, seen, "block", "blocked", { scored, scenario });
      throw new ApiError(403, 0);
    }
    if (scored.score < THRESHOLD)
      return { status: "signed_in" as const, login_id: add(me, at, seen, "allow", "succeeded", { scored, scenario }).id };
    const { id } = add(me, at, seen, "challenge", "waiting_for_code", { scored, scenario });
    return { status: "code_needed" as const, login_id: id, challenge_id: String(id) };
  }

  function enterCode(challenge: string, code: string) {
    const at = now();
    const row = find(Number(challenge));
    if (me.lockedUntil > at) throw new ApiError(403, 0);
    if (outcomeOf(row) !== "waiting_for_code") throw new ApiError(401, 0);
    const current = Math.floor(at / CODE_STEP);
    const step = [current - 1, current, current + 1].find((one) => one > me.lastCode && codeOf(one) === code);
    if (step !== undefined) {
      Object.assign(me, { lastCode: step, wrongCodes: [], lockedUntil: 0 });
      Object.assign(row, { outcome: "succeeded", completed: at, trusted: at });
      return { status: "signed_in" as const };
    }
    me.wrongCodes = [...me.wrongCodes.filter((one) => one > at - LOCK), at];
    if (me.wrongCodes.length < MAX_WRONG_CODES) throw new ApiError(401, 0);
    Object.assign(me, { wrongCodes: [], lockedUntil: at + LOCK });
    Object.assign(row, { decision: "block", outcome: "blocked" });
    throw new ApiError(403, 0);
  }

  function logins(filters: Record<string, string>) {
    const { user, decision, outcome, verdict, reason, min_score, no_history, starting, since, until, before, limit } = filters;
    const newest = (a: Row, b: Row) => b.at - a.at || b.id - a.id;
    const last = before ? find(Number(before)) : undefined;
    const found = rows
      .filter(
        (row) =>
          (!user || row.person.name === user.trim().toLowerCase()) &&
          (!decision || row.decision === decision) &&
          (!outcome || outcomeOf(row) === outcome) &&
          (!verdict || (row.verdict ?? "none") === verdict) &&
          (!reason || row.scored?.reasons.includes(reason)) &&
          (!min_score || (row.scored && row.scored.score >= Number(min_score))) &&
          (!no_history || String(row.scored?.features.no_history === 1) === no_history) &&
          // The invented logins a person starts with. They were never scored.
          (!starting || String(row.outcome === "succeeded" && !row.scored) === starting) &&
          (!since || row.at >= Date.parse(since)) &&
          (!until || row.at < Date.parse(until)) &&
          (!last || newest(last, row) < 0),
      )
      .sort(newest);
    const size = Number(limit ?? 50);
    return { logins: found.slice(0, size).map(listed), next_before: found.length > size ? found[size - 1]!.id : null };
  }

  function judge(id: number, verdict: Verdict, note: string) {
    const row = find(id);
    if (row.scenario === null) throw new ApiError(403, 0);
    row.log.push({ at: now(), old: row.verdict, new: verdict, note: note.trim() });
    row.verdict = verdict;
    row.trusted = verdict === "takeover" ? null : row.completed; // a takeover never counts as usual
    return { verdict };
  }

  function demoCode() {
    const step = Math.floor(now() / CODE_STEP);
    // Never show a used code, because it would be refused.
    return { code: me.lastCode >= step ? null : codeOf(step), next_code_in: 30 - (Math.floor(now() / 1000) % 30) };
  }

  // The same functions as the real one, without those for accounts.
  return {
    mode: async () => ({ demo: true }),
    sameVisitor: async () => null, // nothing is kept, so every visit starts again
    newVisitor: async () => newVisitor(),
    login: async (_me, scenario) => login(scenario),
    demoCode: async () => demoCode(),
    enterCode: async (challenge, code) => enterCode(challenge, code),
    logins: async (filters) => logins(filters),
    incident: async (id) => incident(id),
    judge: async (id, verdict, note) => judge(id, verdict, note),
    cutoffs: async () => cutoffs as unknown as Cutoffs,
    week3: async () => week3 as unknown as Week3,
  } satisfies Partial<typeof realApi>;
}

export const api = browserServer();
