// Every request goes through here. Passwords, codes and tokens stay in memory only.

export type Decision = "reject" | "allow" | "challenge" | "block";
export type Outcome = "wrong_password" | "waiting_for_code" | "code_expired" | "succeeded" | "blocked";
export type Verdict = "real_user" | "takeover";
export type ScenarioName =
  | "new_country_known_device"
  | "usual"
  | "copied_device"
  | "new_device_at_home"
  | "password_guessing_then_copied_device";

export interface Visitor {
  user: string;
  password: string;
  expires_at: string;
  csrf_token: string;
  usual: { ip: string; country: string; asn: number; device: string; os: string; browser: string };
  provider: string;
  earlier_logins: number;
  threshold: number;
}

/** How many days logins and the entries of the analyst log are kept. */
export interface Limits {
  login_days: number;
  log_days: number;
}

/** Who is reading the analyst pages. */
export interface Reader {
  user: string;
  csrf_token: string;
  demo?: Visitor; // only in demo mode
}

export interface Account {
  name: string;
  role: "user" | "analyst";
  csrf_token: string;
}

export interface LoginRow {
  id: number;
  at: string;
  user: string | null;
  ip: string | null;
  country: string | null;
  asn: number | null;
  device: string | null;
  os: string | null;
  browser: string | null;
  score: number | null;
  decision: Decision;
  outcome: Outcome;
  no_history: boolean | null;
  verdict: Verdict | null;
  scenario: ScenarioName | null;
  sample: boolean;
}

export interface Reason {
  code: string;
  points: number;
  text: string;
}

export type Field = "country" | "device" | "os" | "browser" | "asn" | "ip" | "part_of_day_utc";

export interface Incident extends Omit<LoginRow, "reasons"> {
  user_id: number | null;
  role: "user" | "analyst" | null;
  locked_until: string | null;
  reasons: Reason[];
  threshold: number;
  features: Record<string, number | null> | null;
  completed_at: string | null;
  earlier_logins: number;
  last_usual_login: string | null;
  wrong_passwords_before: { count: number; first: string | null; last: string | null };
  compared: Record<Field, { this_login: string | number | null; usual: { value: string | number; share: number }[] }>;
  providers: Record<string, string>; // network number to name, where the name is known
  read_only: boolean;
  own: boolean; // the analyst's own login
  log: {
    at: string;
    analyst: string;
    action: "verdict" | "unlock";
    old_verdict: Verdict | null;
    new_verdict: Verdict | null;
    note: string;
  }[];
}

export interface LoginReply {
  status: "signed_in" | "code_needed";
  login_id: number;
  challenge_id?: string;
}

export type Method = "rules" | "freeman" | "forest" | "xgboost";
type Interval = [number, number];
interface Caught {
  caught: number;
  of: number;
  interval: Interval;
}

export interface MethodResult {
  validation: { overall: number; returning: number }; // the judged period. In test_period that is the test period
  random_would_catch: number;
  detection: Record<"A" | "B" | "C" | "D", Caught & { rate: number }>;
  average_abc: { rate: number; interval: Interval };
  real_takeovers: { with_history: Caught; all: Caught };
}

/** The parts of reports/week3_results.json that the page shows. */
export interface Week3 {
  test_period: { complete_victims: number; methods: Record<Method | "xgboost: comparison only", MethodResult> };
  walk_forward: { pooled: Record<Method, { all: Caught }> };
}

/** reports/cutoffs.json: what the rules would do at each cutoff. */
export interface Cutoffs {
  label: string;
  live_cutoff: number;
  cutoffs: {
    cutoff: number;
    overall: number;
    returning: number;
    average_abc: { rate: number; interval: Interval };
  }[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number, // 0 if there was no answer at all
    readonly waitSeconds: number,
  ) {
    super(`The server answered ${status}`);
  }
}

const GIVE_UP_SECONDS = 10; // on reading. A change is never cut off, because it may have worked

async function call<T>(path: string, body?: unknown, csrf?: string): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(csrf ? { "X-CSRF-Token": csrf } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: body === undefined ? AbortSignal.timeout(GIVE_UP_SECONDS * 1000) : undefined,
    });
    if (reply.ok) return (reply.status === 204 ? undefined : await reply.json()) as T;
  } catch {
    throw new ApiError(0, 0);
  }
  throw new ApiError(reply.status, Number(reply.headers.get("Retry-After") ?? 0));
}

export const api = {
  mode: () => call<{ demo: boolean }>("/mode"),
  limits: () => call<Limits>("/limits"),
  sameVisitor: () => call<Visitor | null>("/demo/visitor"),
  newVisitor: () => call<Visitor>("/demo/visitor", {}),
  login: (me: Visitor, scenario: ScenarioName) =>
    call<LoginReply>("/auth/login", { name: me.user, password: me.password, scenario }),
  passwordLogin: (name: string, password: string) =>
    call<Omit<LoginReply, "login_id">>("/auth/login", { name, password }),
  account: () => call<Account>("/auth/me"),
  logOut: (csrf: string) => call<void>("/auth/logout", {}, csrf),
  signOutEverywhere: (csrf: string) => call<void>("/account/sign-out-everywhere", {}, csrf),
  download: (password: string, code: string, csrf: string) => call<object>("/account/download", { password, code }, csrf),
  deleteAccount: (password: string, code: string, csrf: string) => call<void>("/account/delete", { password, code }, csrf),
  unlock: (user_id: number, note: string, csrf: string) =>
    call<{ unlocked: string }>(`/analyst/users/${user_id}/unlock`, { note }, csrf),
  demoCode: () => call<{ code: string | null; next_code_in: number }>("/demo/codes"),
  enterCode: (challenge_id: string, code: string) =>
    call<{ status: "signed_in" }>("/auth/mfa", { challenge_id, code }),
  logins: (filters: Record<string, string>) =>
    call<{ logins: LoginRow[]; next_before: number | null }>(`/analyst/logins?${new URLSearchParams(filters)}`),
  incident: (id: number) => call<Incident>(`/analyst/logins/${id}`),
  cutoffs: () => call<Cutoffs>("/analyst/results/cutoffs"),
  week3: () => call<Week3>("/analyst/results/week3"),
  judge: (id: number, verdict: Verdict, note: string, csrf: string) =>
    call<{ verdict: Verdict }>(`/analyst/logins/${id}/verdict`, { verdict, note }, csrf),
};

/** What to tell the person. Pages handle the answers that mean something special to them first. */
export function explain(error: unknown): string {
  if (!(error instanceof ApiError)) throw error;
  // For example, this page still holds the token of an earlier login in another tab.
  if (error.status === 403) return "The server refused this. Reload the page, then try again.";
  if (error.status === 429) return `Too many tries. Wait ${error.waitSeconds || 60} seconds, then try again.`;
  if (error.status === 503) return "The server is full or not ready. Try again later.";
  if (error.status === 0 || error.status >= 502) return "The server is not answering. Check that it is running, then try again.";
  return "Something went wrong on the server. Nothing was changed. Try again.";
}
