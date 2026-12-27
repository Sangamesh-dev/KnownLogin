// Plain words for what the API returns.
import type { Incident, LoginRow, Outcome, Reason, Verdict } from "./api";

export const RULES: Record<string, string> = {
  NEW_COUNTRY: "New country",
  FAILED_BURST: "Many wrong passwords just before",
  NEW_DEVICE_TYPE: "New kind of device",
  NEW_NETWORK: "New internet provider",
  NEW_SOFTWARE: "New operating system or browser",
  NEW_IP: "New IP address",
  UNUSUAL_HOUR: "Unusual time of day",
};

export const percent = (share: number, digits = 3) => `${(100 * share).toFixed(digits)}%`;

/** The rules that fired, in one short sentence. */
export function why(reasons: Reason[]): string {
  const [first, ...rest] = reasons.map((reason) => RULES[reason.code] ?? reason.text);
  return `${[first, ...rest.map((text) => text[0]!.toLowerCase() + text.slice(1))].join(", ")}.`;
}

export const STATUS: Record<Outcome, string> = {
  succeeded: "Signed in",
  waiting_for_code: "Waiting for the code",
  code_expired: "Code never entered",
  wrong_password: "Wrong password",
  blocked: "Locked out",
};

export const VERDICTS: Record<Verdict, string> = { real_user: "Real user", takeover: "Takeover" };

const DEVICES: Record<string, string> = { desktop: "Computer", mobile: "Phone", tablet: "Tablet" };
const countries = new Intl.DisplayNames("en", { type: "region" });

export function country(code: string | null): string {
  if (!code) return "Unknown";
  try {
    return countries.of(code) ?? code;
  } catch {
    return code; // not a country code
  }
}

export const deviceType = (kind: string | null) => (kind ? (DEVICES[kind] ?? kind) : "Unknown");

export const device = (row: { device: string | null; os: string | null; browser: string | null }) =>
  row.device || row.os || row.browser
    ? [deviceType(row.device), row.os, row.browser].filter(Boolean).join(", ")
    : "Unknown";

export function points(score: number): string {
  return score === 1 ? "1 point" : `${score} points`;
}

/** How the login ended, in one sentence. */
export function ending(login: Incident | LoginRow): string {
  if (login.outcome === "wrong_password") return "The password was wrong, so nobody got in.";
  if (login.outcome === "blocked") return "Too many wrong codes. This account was locked for a short time.";
  if (login.outcome === "waiting_for_code") return "Waiting for the sign-in code. Nobody is signed in yet.";
  if (login.outcome === "code_expired") return "Nobody got in. The code was never entered.";
  return login.decision === "challenge" ? "Let in after the right sign-in code." : "Let in without a code.";
}

/** "18:00-24:00" in UTC, in the reader's own time on that day. */
export function localHours(hours: string, day: string): string {
  const ahead = -new Date(day).getTimezoneOffset();
  const local = (clock: string) => {
    const minutes = (((Number(clock.slice(0, 2)) * 60 + ahead) % 1440) + 1440) % 1440;
    return [Math.floor(minutes / 60), minutes % 60].map((part) => String(part).padStart(2, "0")).join(":");
  };
  return hours.split("-").map(local).join("-");
}

const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

/** The reader's own time zone. The date only if it is not today. */
export function time(iso: string): string {
  const at = new Date(iso);
  return sameDay(at, new Date()) ? clock.format(at) : `${day.format(at)}, ${clock.format(at)}`;
}
