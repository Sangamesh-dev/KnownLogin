// "Follow a login": one login walks through the system, step by step. The words and points are in flow.ts.
import { Fragment, useEffect, useRef, useState } from "react";
import { type Group, Icon, Legend, Lines, Mark } from "../diagram";
import {
  BOXES,
  type Ending,
  ENDINGS,
  type Example,
  EXAMPLES,
  LEGS,
  LIMIT,
  pathOf,
  type Person,
  type Place,
  POINTS,
  RULE_MS,
  resultOf,
  type Step,
  sum,
  total,
  WHEN,
} from "../flow";
import { Controls, motionOff, show, Speed, usePlayer } from "../player";
import { RULES } from "../words";

const GROUP: Record<Place, Group> = {
  browser: "browser",
  api: "server",
  password: "server",
  redis: "data",
  history: "data",
  rules: "decision",
  points: "decision",
  allow: "decision",
  code: "decision",
  analyst: "person",
};
const TOOL: Partial<Record<Place, string>> = { browser: "React", api: "FastAPI", redis: "Redis", history: "Postgres" };

const PLACES = Object.keys(BOXES) as Place[];

export function FollowLogin() {
  const [example, setExample] = useState(EXAMPLES[0]!);
  const [ending, setEnding] = useState<Ending>("thief");
  const [counted, setCounted] = useState({ turn: 0, rules: 0 }); // how many rules have fired in this turn of their step
  const [reading, setReading] = useState<Place>();
  const details = useRef<HTMLElement>(null);
  const path = pathOf(example, ending);
  const player = usePlayer(path.map((one) => one.ms));
  const { step, frozen, turn, ended, pace, flow, goTo, stop } = player;
  const current = path[step - 1];
  const rulesStep = path.findIndex((one) => one.at === "rules") + 1; // 0 if they are already done
  const rules = counted.turn === turn ? counted.rules : 0;
  const fired =
    step > rulesStep || !rulesStep || (step === rulesStep && motionOff())
      ? example.fired
      : example.fired.slice(0, step === rulesStep ? rules : 0);

  const choose = (example: Example) => {
    setExample(example);
    setEnding("thief");
    goTo(0);
  };

  useEffect(() => {
    if (step !== rulesStep || !step || frozen || rules === example.fired.length) return;
    const timer = setTimeout(() => setCounted({ turn, rules: rules + 1 }), RULE_MS * pace);
    return () => clearTimeout(timer);
  }, [step, rulesStep, frozen, turn, pace, rules, example]);

  useEffect(() => show(details.current), [reading]);

  const read = (place: Place) => {
    stop();
    setReading(reading === place ? undefined : place);
  };
  const close = () => {
    flow.current?.querySelector<HTMLElement>(`[data-place="${reading}"] button`)?.focus();
    setReading(undefined);
  };

  const before = example.before ?? [];
  const passed = [...before, ...path.slice(0, step)];
  const person = path.slice(0, step).reduce((who, one) => one.person ?? who, example.person);
  const shown = Object.assign({}, ...passed.map((one) => one.shows)) as NonNullable<Step["shows"]>;
  const doneLegs = [...before, ...path.slice(0, Math.max(0, step - 1))].flatMap((one) => one.legs);

  return (
    <>
      <div className="bar-row">
        <select
          className="pick"
          aria-label="Example"
          value={example.title}
          onChange={(event) => choose(EXAMPLES.find((one) => one.title === event.target.value)!)}
        >
          {EXAMPLES.map((one) => (
            <option key={one.title}>{one.title}</option>
          ))}
        </select>
        <div className="buttons examples" role="group" aria-label="Example">
          {EXAMPLES.map((one) => (
            <button key={one.title} type="button" aria-pressed={one === example} onClick={() => choose(one)}>
              {one.title}
            </button>
          ))}
        </div>
        <Speed player={player} />
      </div>

      <Controls player={player} say={current?.say ?? (ended ? resultOf(example, ending) : example.start)}>
        {step > example.steps.length && example.endings && (
          <div className="buttons ends" role="group" aria-label="Who is it?">
            {(Object.keys(ENDINGS) as Ending[]).map((one) => (
              <button
                key={one}
                type="button"
                aria-pressed={one === ending}
                onClick={() => {
                  setEnding(one);
                  goTo(example.steps.length + 1, true);
                }}
              >
                {ENDINGS[one]}
              </button>
            ))}
          </div>
        )}
      </Controls>

      <div
        className="flow"
        ref={flow}
        role="group"
        aria-label="The way of a login"
        data-start={(step === 0 && !example.before) || undefined}
        data-frozen={frozen || undefined}
        style={{ "--pace": pace } as React.CSSProperties}
      >
        {PLACES.map((place) => {
          const [text, tone] = shown[place] ?? [];
          const active = current?.at === place;
          const seen = passed.some((one) => one.at === place || one.legs.some((leg) => leg.split(" ").includes(place)));
          const live = place === "points" && fired.length > 0; // it counts while the rules fire
          const numbers = path.flatMap((one, at) => (one.at === place ? [at + 1] : []));
          return (
            <div
              key={place}
              className={active ? "box now" : "box"}
              data-place={place}
              data-group={GROUP[place]}
              data-state={active ? "now" : seen || live ? "done" : "future"}
              data-tone={active ? current.tone : undefined}
              style={{ gridArea: place }}
            >
              <Mark icon={place} tool={TOOL[place]} />
              <button
                type="button"
                aria-expanded={reading === place}
                aria-controls={reading === place ? "details" : undefined}
                aria-current={active ? "step" : undefined}
                onClick={() => read(place)}
              >
                {BOXES[place].name}
              </button>
              {numbers.length > 0 && (
                <span className="number" aria-hidden="true">
                  {numbers.length > 2 ? `${numbers[0]}–${numbers.at(-1)}` : numbers.join(", ")}
                </span>
              )}
              <small>{BOXES[place].role}</small>
              {place === "browser" && <Who {...person} />}
              {place === "rules" && <RuleList fired={fired} />}
              {place === "points" && <Count fired={fired} />}
              {text && <p className={tone ? `label ${tone}` : "fact"}>{text}</p>}
            </div>
          );
        })}
        <Lines legs={LEGS} now={current} done={doneLegs} turn={turn} />
      </div>

      <Legend groups={["browser", "server", "data", "decision", "person"]} />

      {reading && (
        <section className="panel details" id="details" ref={details} aria-labelledby="box">
          <h2 id="box">{BOXES[reading].name}</h2>
          <button type="button" onClick={close}>
            Close
          </button>
          <dl>
            {(["does", "why", "fails"] as const).map((part) => (
              <div key={part}>
                <dt>
                  <h3>{{ does: "What it does", why: "Why it is there", fails: "If it fails" }[part]}</h3>
                </dt>
                <dd>{BOXES[reading][part]}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      <AsText example={example} />
      <RuleCards />
      <Misses />
    </>
  );
}

function Who({ who, has }: Person) {
  return (
    <div className="person">
      <Icon name={who} />
      <p>
        <b>{who}</b>
      </p>
      <ul>
        {has.map((one) => (
          <li key={one}>{one}</li>
        ))}
      </ul>
    </div>
  );
}

function RuleList({ fired }: { fired: string[] }) {
  return (
    <ul className="rules">
      {POINTS.map(([code, points]) => (
        <li key={code} data-fired={fired.includes(code) || undefined}>
          <span>{RULES[code]}</span>
          <span className={fired.includes(code) ? "mark" : undefined}>
            {fired.includes(code) && "+"}
            {points}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Count({ fired }: { fired: string[] }) {
  return (
    <div className="counter">
      <p className="count">{total(fired)}</p>
      <div className="bar" aria-hidden="true">
        {POINTS.filter(([code]) => fired.includes(code)).map(([code, points]) => (
          <span key={code} style={{ width: `${(100 * points) / (2 * LIMIT)}%` }} />
        ))}
        <i style={{ left: "50%" }}>
          <b>{LIMIT}</b>
        </i>
      </div>
    </div>
  );
}

function RuleCards() {
  return (
    <section>
      <h2>The seven rules</h2>
      <p>
        We add up the points of the rules that fire. From {LIMIT}, the login needs a code. Points alone never lock an
        account.
      </p>
      <ul className="cards">
        {POINTS.map(([code, points]) => (
          <li key={code} className="panel">
            <h3>{RULES[code]}</h3>
            <b className="mark">{points} points</b>
            <p>{WHEN[code]}</p>
          </li>
        ))}
      </ul>
      <p>What we do not know never counts as new.</p>
    </section>
  );
}

function Misses() {
  return (
    <section>
      <h2>What it misses</h2>
      <ul className="cards">
        <li className="panel">
          <h3>A thief in the same country with a copied device</h3>
          <p>
            Almost nothing about this login is new. The rules caught only 0.4% of the ones we simulated for our tests.
          </p>
        </li>
        <li className="panel">
          <h3>A thief who makes the very first login</h3>
          <p>
            There are no earlier logins to compare with. We let the first login of a new account in without a code and mark
            it “no history”. If an account has logged in before, or is older than 30 days, we ask for a code.
          </p>
        </li>
      </ul>
    </section>
  );
}

/** The same content without the diagram. */
function AsText({ example }: { example: Example }) {
  const line = ({ say, at }: Step) => (
    <li key={say}>
      {say}
      {at === "rules" && ` ${sum(example.fired)}`}
    </li>
  );
  return (
    <details className="as-text">
      <summary>Read it as text</summary>
      <h2>{example.title}</h2>
      <ol>{example.steps.map(line)}</ol>
      {!example.endings && <p>Result: {example.result}</p>}
      {example.endings &&
        (Object.keys(ENDINGS) as Ending[]).map((one) => (
          <Fragment key={one}>
            <h3>{ENDINGS[one]}</h3>
            <ol start={example.steps.length + 1}>{example.endings![one].steps.map(line)}</ol>
            <p>Result: {example.endings![one].result}</p>
          </Fragment>
        ))}
    </details>
  );
}
