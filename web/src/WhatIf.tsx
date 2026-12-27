import { useCallback, useEffect, useId, useState } from "react";
import { api, ApiError, explain, type Cutoffs, type Incident } from "./api";
import { DecisionLabel, Message } from "./parts";
import { percent } from "./words";

/** A share that is not zero must not look like zero. */
const small = (share: number) => (share > 0 && share < 0.00005 ? "under 0.01%" : percent(share, 2));

/** Try another cutoff. It only reads saved numbers and changes nothing on the server. */
export function WhatIf({ login, expired }: { login?: Incident; expired: () => void }) {
  const [saved, setSaved] = useState<Cutoffs>();
  const [problem, setProblem] = useState<string>();
  const [chosen, setChosen] = useState<number>(); // a position in saved.cutoffs
  const id = useId();
  const load = useCallback(async () => {
    setProblem(undefined);
    try {
      setSaved(await api.cutoffs());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expired();
      else setProblem(explain(error));
    }
  }, [expired]);
  useEffect(() => void load(), [load]);

  if (problem) return <Message action={<button type="button" onClick={load}>Try again</button>}>{problem}</Message>;
  if (!saved) return <p role="status">Loading</p>;

  const { cutoffs, live_cutoff } = saved;
  const position = cutoffs.findIndex((one) => one.cutoff === live_cutoff);
  const live = cutoffs[position]!;
  const now = cutoffs[chosen ?? position]!;
  const asked = login && login.score !== null && !login.no_history && login.score >= now.cutoff;
  return (
    <div className="what-if">
      <p>Move the cutoff. A lower one catches more attacks, but asks more real users for a code.</p>
      <label htmlFor={id}>
        Ask for a code at <b>{now.cutoff} points</b>
      </label>
      <input
        id={id}
        type="range"
        min={0}
        max={cutoffs.length - 1}
        value={chosen ?? position}
        onChange={(event) => setChosen(Number(event.target.value))}
        aria-valuetext={`${now.cutoff} points`}
      />
      <p role="status">
        {!login ? (
          `At ${now.cutoff}, we would ask for a code at ${small(now.overall)} of all logins.`
        ) : login.role === "analyst" ? (
          "This is an analyst, who always needs a code. The cutoff changes nothing here."
        ) : login.no_history ? (
          login.decision === "allow" ? (
            "This was the first login ever, so it would be allowed at every cutoff."
          ) : (
            "There were no earlier logins to compare it with, and it was not the first login of a new account. It needs a code at every cutoff."
          )
        ) : (
          <>
            {login.decision === "block" ? "Without the lock, at" : "At"} {now.cutoff}, this login with {login.score} points would be:{" "}
            <DecisionLabel decision={asked ? "challenge" : "allow"} />
          </>
        )}
      </p>
      <table className="rates">
        <thead>
          <tr>
            <td />
            <th scope="col">At {now.cutoff}</th>
            <th scope="col">Live, {live.cutoff}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">All logins asked for a code</th>
            <td>{small(now.overall)}</td>
            <td>{small(live.overall)}</td>
          </tr>
          <tr>
            <th scope="row">Returning users' logins asked for a code</th>
            <td>{small(now.returning)}</td>
            <td>{small(live.returning)}</td>
          </tr>
          <tr>
            <th scope="row">
              Simulated attacks caught <small>average of types A, B and C, with the 95% interval</small>
            </th>
            {[now, live].map(({ average_abc: { rate, interval } }, index) => (
              <td key={index}>
                {percent(rate, 1)}{" "}
                <small>
                  {percent(interval[0], 1)} to {percent(interval[1], 1)}
                </small>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      <small>{saved.label[0]!.toUpperCase() + saved.label.slice(1)}.</small>
      <p>
        <b>Preview only. The live cutoff stays at {live_cutoff}.</b>
      </p>
    </div>
  );
}
