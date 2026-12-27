import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api, ApiError, explain, type Method, type MethodResult, type Week3 } from "../api";
import { Message } from "../parts";
import { WhatIf } from "../WhatIf";
import { percent } from "../words";

const METHODS: [Method, name: string, what: string][] = [
  ["rules", "Rules (live)", "seven simple rules, points added up"],
  ["xgboost", "XGBoost", "machine learning, trained on simulated attacks"],
  ["freeman", "Freeman-style score", "statistics from a research paper"],
  ["forest", "Isolation Forest", "machine learning, looks for odd logins"],
];

const TYPES = [
  ["A", "New IP address and new device, any country"],
  ["B", "New IP address and new device, the usual country"],
  ["C", "New IP address, but the usual country and a copied device"],
  ["D", "Everything copied from an earlier login. This is a control: no method should catch it"],
] as const;

interface Row {
  caught: string;
  rate: number;
  interval: [number, number];
  random?: number;
}

/** One line per method: a dot for the share, a line for its 95% interval, on a scale from 0% to 100%. */
function Shares({ title, digits, row }: { title: ReactNode; digits: number; row: (method: Method) => Row }) {
  return (
    <table className="shares">
      <caption>{title}</caption>
      <thead className="hidden">
        <tr>
          <th scope="col">Method</th>
          <td />
          <th scope="col">Caught, with the 95% interval</th>
        </tr>
      </thead>
      <tbody>
        {METHODS.map(([method, name]) => {
          const { caught, rate, interval, random } = row(method);
          const [low, high] = interval;
          return (
            <tr key={method}>
              <th scope="row">{name}</th>
              <td aria-hidden="true">
                <div className="range">
                  <i style={{ left: percent(low), width: percent(high - low) }} />
                  {random !== undefined && <s style={{ left: percent(random) }} />}
                  <b style={{ left: percent(rate) }} />
                </div>
              </td>
              <td>
                {caught}{" "}
                <small>
                  {percent(low, digits)} to {percent(high, digits)}
                </small>
                {random !== undefined && <span className="hidden">, by chance {percent(random, digits)}</span>}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function Results({ expired }: { expired: () => void }) {
  const [saved, setSaved] = useState<Week3>();
  const [problem, setProblem] = useState<string>();
  const load = useCallback(async () => {
    setProblem(undefined);
    try {
      setSaved(await api.week3());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expired();
      else setProblem(explain(error));
    }
  }, [expired]);
  useEffect(() => void load(), [load]);

  if (problem) return <Message action={<button type="button" onClick={load}>Try again</button>}>{problem}</Message>;
  if (!saved) return <p className="loading" role="status">Loading</p>;

  const { methods, complete_victims } = saved.test_period;
  const real = (method: Method) => methods[method].real_takeovers;
  const { with_history: rules, all } = real("rules");
  const { with_history: xgboost, all: xgboostAll } = real("xgboost");
  const same = methods["xgboost: comparison only"];
  const pooled = saved.walk_forward.pooled;
  const drawn = (result: MethodResult, share: { rate: number; interval: [number, number] }): Row => ({
    caught: percent(share.rate, 1),
    rate: share.rate,
    interval: share.interval,
    random: result.random_would_catch,
  });
  return (
    <div className="results">
      <section className="panel">
        <h2>
          XGBoost won on simulated attacks, but the rules caught {all.caught} of {all.of} labelled takeovers
          against {xgboostAll.caught}
        </h2>
        <p>
          Labelled means marked as a takeover in the research data, which is synthesized from real logins. KnownLogin has not
          been tested on a live service.
        </p>
        <p>
          So the simple rules stayed live. We fixed the rule for this choice before we saw these results, and opened the
          test period only once. {all.of} cases are few, so this does not prove that the rules are better.
        </p>
        <Shares
          title={
            <>
              <span className="label">Labelled</span> Labelled takeovers caught, of {all.of}
            </>
          }
          digits={0}
          row={(method) => {
            const { caught, of, interval } = real(method).all;
            return { caught: `${caught} of ${of}`, rate: caught / of, interval };
          }}
        />
        <p className="key">
          <span className="range" aria-hidden="true">
            <i /> <b />
          </span>
          The dot is what we measured. The line is the 95% interval: with so few cases, the true share could be anywhere on it.
          The scale runs from 0% to 100%.
        </p>
        <p>
          {all.of - rules.of} of the {all.of} were the very first login of an account, and no method can compare those with
          anything. Of the {rules.of} with login history, the rules caught {rules.caught} and XGBoost {xgboost.caught}.
        </p>
      </section>

      <section className="panel">
        <h2>How often each method asked for a code</h2>
        <p>
          Isolation Forest caught the most labelled takeovers, but it asked almost twice as often as planned. The plan was at
          most 5% of all logins.
        </p>
        <table className="rates">
          <thead>
            <tr>
              <th scope="col">Method</th>
              <th scope="col">All logins</th>
              <th scope="col">Returning users</th>
            </tr>
          </thead>
          <tbody>
            {METHODS.map(([method, name, what]) => (
              <tr key={method}>
                <th scope="row">
                  {name} <small>{what}</small>
                </th>
                <td>{percent(methods[method].validation.overall, 2)}</td>
                <td>{percent(methods[method].validation.returning, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          Asking for exactly as many codes as the rules, XGBoost caught {percent(same.average_abc.rate, 1)} of simulated
          attacks and {same.real_takeovers.all.caught} of {same.real_takeovers.all.of} labelled takeovers.
        </p>
      </section>

      <section className="panel">
        <h2>What if the cutoff were different?</h2>
        <WhatIf expired={expired} />
        <p>
          These numbers are from an earlier period than the results above, so they differ a little. We never tried other
          cutoffs on the test period.
        </p>
      </section>

      <section className="panel simulated">
        <h2>Simulated attacks</h2>
        <p>
          We made these attacks ourselves, from {complete_victims.toLocaleString("en")} users of the same test period. They
          show what a method can notice. They do not show how many real attackers it would stop.
        </p>
        <Shares
          title={
            <>
              <span className="label">Simulated</span> Average of types A, B and C
            </>
          }
          digits={1}
          row={(method) => drawn(methods[method], methods[method].average_abc)}
        />
        <p className="key">
          <span className="range" aria-hidden="true">
            <s />
          </span>
          The short mark is what the same number of codes would catch if we asked at random. A dot on or left of it means the
          method has no skill there.
        </p>
        <div className="types">
          {TYPES.map(([type, text]) => (
            <Shares
              key={type}
              title={
                <>
                  <b>Type {type}.</b> {text}
                </>
              }
              digits={1}
              row={(method) => drawn(methods[method], methods[method].detection[type])}
            />
          ))}
        </div>
      </section>

      <section className="panel">
        <h2>What these numbers cannot tell you</h2>
        <ul>
          <li>
            <b>Few labelled cases.</b> With {all.of} takeovers, the intervals of the rules and XGBoost overlap. From June to
            November the rules caught {pooled.rules.all.caught} of {pooled.rules.all.of} and XGBoost{" "}
            {pooled.xgboost.all.caught}, but that includes the same {all.of}, so it is not separate proof.
          </li>
          <li>
            <b>The labels may favour the rules.</b> Only takeovers that someone noticed are labelled. Logins from another
            country may be easier to notice, and the rules give those the most points.
          </li>
          <li>
            <b>First logins are a blind spot.</b> There is nothing to compare them with, so a new account gets in without a code.
          </li>
          <li>
            <b>A good copy gets through.</b> A thief in the usual country who copies the device looks like the user. That is
            type C.
          </li>
          <li>
            <b>Why XGBoost missed them.</b> It learned from simulated attacks that almost always used a new device. Most
            labelled takeovers used a kind of device the user already had.
          </li>
          <li>
            <b>The data is synthesized.</b> It was made from real login behaviour, and the takeovers are
            labels in that data. Nobody has tested KnownLogin on a real service.
          </li>
        </ul>
      </section>
    </div>
  );
}
