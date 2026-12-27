// Small pieces that more than one page uses.
import { type ReactNode, type RefObject, useEffect, useState } from "react";
import type { Decision, Outcome, Reason, Verdict } from "./api";
import { RULES, VERDICTS } from "./words";

const DECISIONS: Record<Decision, [string, string]> = {
  allow: ["Allowed", "good"],
  challenge: ["Code needed", "careful"],
  block: ["Blocked", "bad"],
  reject: ["Refused", "bad"],
};

/** With the outcome, it also says that a right code let the login in. */
export function DecisionLabel({ decision, outcome }: { decision: Decision; outcome?: Outcome }) {
  const [words, tone] = DECISIONS[decision];
  return (
    <>
      <span className={`label ${tone}`}>{words}</span>
      {decision === "challenge" && outcome === "succeeded" && (
        <>
          {" "}
          <span className="label good">Let in</span>
        </>
      )}
    </>
  );
}

export function VerdictLabel({ verdict }: { verdict: Verdict }) {
  return <span className={`label ${verdict === "takeover" ? "bad" : "good"}`}>{VERDICTS[verdict]}</span>;
}

export function Message({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="message" role="alert">
      <p>{children}</p>
      {action}
    </div>
  );
}

/** The rules that fired, end to end, against the line where we ask for a code. */
export function PointsBar({ reasons, score, limit }: { reasons: Reason[]; score: number; limit: number }) {
  const whole = Math.max(2 * limit, score); // puts the line in the middle
  const width = (points: number) => ({ width: `${(100 * points) / whole}%` });
  return (
    <div className="points">
      <p>
        <strong>{score} points.</strong> We ask for a code at {limit}.
      </p>
      <div className="bar" aria-hidden="true">
        {reasons.map((reason) => (
          <span key={reason.code} style={width(reason.points)} />
        ))}
        <i style={{ left: `${(100 * limit) / whole}%` }}>
          <b>{limit}</b>
        </i>
      </div>
    </div>
  );
}

export function Reasons({ reasons, score, codes }: { reasons: Reason[]; score: number; codes?: boolean }) {
  if (!reasons.length) return <p>No rule fired. Everything about this login was usual.</p>;
  return (
    <table className="reasons">
      <thead>
        <tr>
          <th scope="col">Rule</th>
          <th scope="col">Points</th>
        </tr>
      </thead>
      <tbody>
        {reasons.map((reason) => (
          <tr key={reason.code}>
            <td>
              {RULES[reason.code] ?? reason.text}
              {codes && <small className="mono">{reason.code}</small>}
            </td>
            <td>{reason.points}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row">Total</th>
          <td>{score}</td>
        </tr>
      </tfoot>
    </table>
  );
}

/** The icon is a tick for 2 seconds. The status is always there, so that screen readers notice its new words. */
export function CopyButton({ text, name }: { text: string; name: string }) {
  const [said, setSaid] = useState<"" | "Copied" | "Not copied">("");
  useEffect(() => {
    if (!said) return;
    const timer = window.setTimeout(() => setSaid(""), 2000);
    return () => window.clearTimeout(timer);
  }, [said]);
  return (
    <>
      <button
        type="button"
        className="copy"
        aria-label={`Copy ${name} ${text}`}
        title={said || "Copy"}
        data-said={said || undefined}
        onClick={async () => {
          setSaid("");
          try {
            await navigator.clipboard.writeText(text);
            setSaid("Copied");
          } catch {
            setSaid("Not copied"); // the browser refused, for example on a page without a secure connection
          }
        }}
      >
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          {said === "Copied" ? (
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          ) : said ? (
            <path d="M6 6l12 12M18 6L6 18" />
          ) : (
            <path d="M9 9h11v11H9zM15 9V4H4v11h5" />
          )}
        </svg>
      </button>
      <span className="hidden" role="status">
        {said}
      </span>
    </>
  );
}

/** Move the keyboard and screen reader to a heading when what it names appears. */
export function useFocusOn(target: RefObject<HTMLElement | null>, when: unknown) {
  useEffect(() => {
    if (when) target.current?.focus();
  }, [target, when]);
}
