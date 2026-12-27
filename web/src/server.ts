// Every request goes through here. Passwords, codes and tokens stay in memory only.
// The browser demo on GitHub Pages has demo/server.ts in its place: see vite.config.ts.
import { ApiError, type Account, type Cutoffs, type Incident, type Limits, type LoginReply, type LoginRow, type ScenarioName, type Verdict, type Visitor, type Week3 } from "./api";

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
