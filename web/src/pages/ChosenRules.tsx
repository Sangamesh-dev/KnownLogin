// "How we chose the rules": the study of weeks 1 to 3. tests/test_flow.py compares the numbers with its results.
import { useEffect, useRef } from "react";
import { type Leg, Lines } from "../diagram";
import { Controls, show, Speed, usePlayer } from "../player";
import { Link } from "../router";

const STEPS = [
  ["Data", "Logins up to November 2020 from a research dataset. They were synthesized from real login behaviour.", "We start with a research dataset, because we have no real users."],
  ["Time split", "The oldest 60% to learn from, the next 20% to compare, and the newest 20% only for the final test.", "We split it by time, so the test has only later logins than the ones we learned from."],
  ["Features", "12 facts about each login, such as “new country”. They use only what happened before it.", "We turn each login into 12 facts, such as “new country”."],
  ["Simulated attacks", "Thieves we made up ourselves, because the data has few labelled takeovers.", "Few takeovers are labelled, so we make up thieves of our own."],
  ["Four methods", "Our rules, a score from a research paper, and two kinds of machine learning.", "Four methods then look for the thieves in the same logins."],
  ["Locked test", "We froze the code and the decision rule first. Then we opened the test period once.", "We freeze everything, and only then open the test period, once."],
  ["Rules go live", "XGBoost missed one condition of the decision rule, so the seven rules stayed.", "XGBoost misses one condition of our decision rule, so the seven rules go live."],
] as const;
const STEP_MS = 3500;
const place = (at: number) => `step${at + 1}`;
const LEGS = STEPS.slice(1).map((_, at): Leg => `${place(at)} ${place(at + 1)}`); // from each step to the next

/** Rules against XGBoost, in the test period. */
export const SIMULATED = { rules: 32.8, xgboost: 58.1 };
export const TAKEOVERS = { all: 16, withHistory: 11, rules: 9, xgboost: 4 };
const NAMES = [["rules", "Rules"], ["xgboost", "XGBoost"]] as const;

export function ChosenRules() {
  const player = usePlayer(STEPS.map(() => STEP_MS));
  const { step, ended, turn, pace, frozen, flow } = player;
  const outcome = useRef<HTMLElement>(null);
  useEffect(() => {
    if (ended) show(outcome.current);
  }, [ended]);
  const leg = LEGS[step - 2]; // the arrow that leads to this step

  return (
    <>
      <div className="bar-row">
        <p className="offline">
          <b>This ran offline, not in the live app.</b> The live app only uses its result, the seven rules.
        </p>
        <Speed player={player} />
      </div>
      <Controls
        player={player}
        say={
          STEPS[step - 1]?.[2] ??
          (ended
            ? `XGBoost won on simulated attacks. The rules caught ${TAKEOVERS.rules} of ${TAKEOVERS.all} labelled takeovers against ${TAKEOVERS.xgboost}, so they stayed.`
            : "Why rules, and not machine learning? Follow the study in seven steps.")
        }
      />
      <div
        className="flow study"
        ref={flow}
        data-start={step === 0 || undefined}
        data-frozen={frozen || undefined}
        style={{ "--pace": pace } as React.CSSProperties}
      >
        <ol>
          {STEPS.map(([title, text], at) => (
            <li
              key={title}
              className={at + 1 === step ? "box now" : "box"}
              data-place={place(at)}
              data-state={at + 1 === step ? "now" : at + 1 < step ? "done" : "future"}
              aria-current={at + 1 === step ? "step" : undefined}
            >
              <h2>{title}</h2>
              <span className="number" aria-hidden="true">
                {at + 1}
              </span>
              <p>{text}</p>
            </li>
          ))}
        </ol>
        <Lines legs={LEGS} now={leg && { legs: [leg] }} done={LEGS.slice(0, Math.max(0, step - 2))} turn={turn} />
      </div>

      <section ref={outcome}>
        <h2>What the test showed</h2>
        <div className="outcome">
          <figure className="panel">
            <figcaption>
              <span className="label">Simulated</span>
              <b>Attacks we made ourselves: XGBoost won</b>
              <small>Share that was caught, on average for types A to C</small>
            </figcaption>
            {NAMES.map(([method, name]) => (
              <div key={method} className="measured">
                <span>{name}</span>
                <b>{SIMULATED[method]}%</b>
                <div className="bar" aria-hidden="true">
                  <span style={{ width: `${SIMULATED[method]}%` }} />
                </div>
              </div>
            ))}
          </figure>
          <figure className="panel">
            <figcaption>
              <span className="label">Labelled</span>
              <b>Takeovers marked in the data: the rules won</b>
              <small>One square for each of the {TAKEOVERS.all}, filled if it was caught</small>
            </figcaption>
            {NAMES.map(([method, name]) => (
              <div key={method} className="measured">
                <span>{name}</span>
                <b>
                  {TAKEOVERS[method]} of {TAKEOVERS.all}{" "}
                  <small>
                    ({TAKEOVERS[method]} of {TAKEOVERS.withHistory} with login history)
                  </small>
                </b>
                <div className="squares" aria-hidden="true">
                  {Array.from({ length: TAKEOVERS.all }, (_, at) => (
                    <i key={at} data-caught={at < TAKEOVERS[method] || undefined} />
                  ))}
                </div>
              </div>
            ))}
          </figure>
        </div>
        <p>
          The other five takeovers were the very first login of an account. There was nothing to compare them with, so no
          method could catch them.
        </p>
      </section>

      <section>
        <h2>Why the rules stayed</h2>
        <ul className="plain">
          <li>
            We set the decision rule before we saw any test result. A new method had to catch at least as many labelled
            takeovers as the rules, and XGBoost did not.
          </li>
          <li>
            That comparison let both ask for the same number of codes. XGBoost then caught 56.1% of the simulated attacks
            against 32.8%, and still 4 of the 16 takeovers.
          </li>
          <li>
            Isolation Forest caught 10 of the 16, but it asked for a code on 9.63% of all logins. The plan was at most 5%.
          </li>
        </ul>
      </section>

      <section>
        <h2>What this does not prove</h2>
        <ul className="plain">
          <li>The data is synthesized. Nobody has tested KnownLogin on a real service.</li>
          <li>11 takeovers with login history are too few to prove which method is better.</li>
          <li>Simulated attacks show what a method can notice, not how many real thieves it would stop.</li>
        </ul>
        <p>
          <Link href="/results">See all model results</Link>
        </p>
      </section>
    </>
  );
}
