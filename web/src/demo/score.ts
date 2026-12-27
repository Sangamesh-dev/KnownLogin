// Scores a login in the browser as scoring.py does in Postgres, with the same rules and the same cutoff.
// tests/parity.spec.ts compares the two.
import live from "../../../models/live/live.json" with { type: "json" };
import saved from "../../../models/live/rules.json" with { type: "json" };

export const THRESHOLD = live.threshold;
export const RULES = saved.rules;
export const HOUR = 3_600_000;

/** What was seen of a login. Null means unknown, which never counts as new. */
export interface Seen {
  ip: string | null;
  country: string | null;
  asn: number | null;
  device: string | null;
  os: string | null;
  browser: string | null;
}

/** An earlier try, with the time from which it counts as usual or as a wrong password. */
export interface Past extends Seen {
  trusted: number | null;
  failed: number | null;
}

export type Features = Record<string, number | null>;

/** 0 to 3: the quarter of the day in UTC. */
export const quarter = (at: number) => Math.floor(new Date(at).getUTCHours() / 6);

export function features(history: Past[], seen: Seen, at: number): Features {
  const earlier = history.filter((one) => one.trusted !== null && one.trusted < at);
  function share<T>(value: T | null, of: (one: Past) => T | null) {
    const known = earlier.map(of).filter((one) => one !== null);
    return value === null || !known.length ? null : known.filter((one) => one === value).length / known.length;
  }
  const isNew = (share: number | null) => (share === null ? null : Number(share === 0));
  const failures = (hours: number) =>
    history.filter((one) => one.failed !== null && one.failed < at && one.failed >= at - hours * HOUR).length;
  return {
    new_ip: isNew(share(seen.ip, (one) => one.ip)),
    new_device_type: isNew(share(seen.device, (one) => one.device)),
    new_os: isNew(share(seen.os, (one) => one.os)),
    country_share: share(seen.country, (one) => one.country),
    asn_share: share(seen.asn, (one) => one.asn),
    browser_share: share(seen.browser, (one) => one.browser),
    hour_share: share(quarter(at), (one) => quarter(one.trusted!)),
    hours_since_last_success: earlier.length ? (at - Math.max(...earlier.map((one) => one.trusted!))) / HOUR : null,
    fails_1h: failures(1),
    fails_24h: failures(24),
    prior_successes: earlier.length,
    no_history: Number(!earlier.length),
  };
}

const COMPARE: Record<string, (a: number, b: number) => boolean> = {
  "=": (a, b) => a === b,
  "<": (a, b) => a < b,
  ">=": (a, b) => a >= b,
};

/** The conditions in rules.json are SQL. These three signs, AND and OR are all that they use. */
export function holds(condition: string, features: Features): boolean {
  return condition.split(" OR ").some((part) =>
    part.split(" AND ").every((test) => {
      const [, name, sign, number] = /^(\w+) (=|<|>=) ([\d.]+)$/.exec(test) ?? [];
      const value = features[name!];
      if (value === undefined) throw new Error(`Cannot read this rule: ${condition}`);
      return value !== null && COMPARE[sign!]!(value, Number(number));
    }),
  );
}

export function score(history: Past[], seen: Seen, at: number) {
  const found = features(history, seen, at);
  const fired = RULES.filter((rule) => holds(rule.condition, found));
  return {
    features: found,
    score: fired.reduce((sum, rule) => sum + rule.weight, 0),
    reasons: fired.map((rule) => rule.code),
  };
}
