// "Follow a login": one login walks through the system, step by step. The words and points are in flow.ts.
import { Fragment, useEffect, useRef, useState } from "react";
import { type Group, Icon, Legend, Lines, Mark, Owners } from "../diagram";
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
import { Link } from "../router";
import { RULES } from "../words";

interface Playing {
  example: Example;
  ending: Ending;
  step: number; // 0 is the first frame, and the one after the last step is the result
  fired: number; // how many rules have fired so far in the step of the rules
  on: boolean;
  frozen: boolean; // stopped in the middle of a step
  turn: number; // a new number starts the movement of a step again
}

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
const first = (example: Example): Playing => ({ example, ending: "thief", step: 0, fired: 0, on: false, frozen: false, turn: 0 });
const motionOff = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export function HowItWorks({ demo }: { demo: boolean }) {
  const [now, setNow] = useState(() => first(EXAMPLES[0]!));
  const [pace, setPace] = useState(1);
  const [reading, setReading] = useState<Place>();
  const flow = useRef<HTMLDivElement>(null);
  const details = useRef<HTMLElement>(null);
  const { example, ending, step, on, frozen, turn } = now;
  const path = pathOf(example, ending);
  const current = path[step - 1];
  const rulesStep = path.findIndex((one) => one.at === "rules") + 1; // 0 if they are already done
  const fired =
    step > rulesStep || !rulesStep || (step === rulesStep && motionOff())
      ? example.fired
      : example.fired.slice(0, step === rulesStep ? now.fired : 0);
  const ended = step > path.length;

  const goTo = (step: number, change: Partial<Playing> = {}) =>
    setNow((was) => ({ ...was, step, fired: 0, frozen: false, turn: was.turn + 1, ...change }));
  const stop = () => setNow((was) => (was.on ? { ...was, on: false, frozen: true } : was));

  // The clock of a step starts again after a pause.
  useEffect(() => {
    if (!on) return;
    const timer = setTimeout(
      () => setNow((was) => (ended ? { ...was, on: false } : { ...was, step: step + 1, fired: 0, turn: was.turn + 1 })),
      (current?.ms ?? 0) * pace,
    );
    return () => clearTimeout(timer);
  }, [on, turn, pace, step, ended, current?.ms]);

  useEffect(() => {
    if (step !== rulesStep || !step || frozen || now.fired === example.fired.length) return;
    const timer = setTimeout(() => setNow((was) => ({ ...was, fired: was.fired + 1 })), RULE_MS * pace);
    return () => clearTimeout(timer);
  }, [step, rulesStep, frozen, turn, pace, now.fired, example]);

  // Nothing plays where nobody sees it.
  useEffect(() => {
    const hide = () => document.hidden && stop();
    document.addEventListener("visibilitychange", hide);
    return () => document.removeEventListener("visibilitychange", hide);
  }, []);

  // In braces, because newer browsers return a promise, and an effect must not.
  const show = (target?: Element | null) => {
    target?.scrollIntoView({ block: "nearest", behavior: motionOff() ? "auto" : "smooth" });
  };
  useEffect(() => {
    if (step) show(flow.current?.querySelector(".box.now"));
  }, [step, turn]);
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
    <div className="how">
      <div className="bar-row">
        <select
          className="pick"
          aria-label="Example"
          value={example.title}
          onChange={(event) => setNow(first(EXAMPLES.find((one) => one.title === event.target.value)!))}
        >
          {EXAMPLES.map((one) => (
            <option key={one.title}>{one.title}</option>
          ))}
        </select>
        <div className="buttons examples" role="group" aria-label="Example">
          {EXAMPLES.map((one) => (
            <button key={one.title} type="button" aria-pressed={one === example} onClick={() => setNow(first(one))}>
              {one.title}
            </button>
          ))}
        </div>
        <div className="buttons speed" role="group" aria-label="Speed">
          <button type="button" aria-pressed={pace === 2} onClick={() => setPace(2)}>
            Slow
          </button>
          <button type="button" aria-pressed={pace === 1} onClick={() => setPace(1)}>
            Normal
          </button>
        </div>
      </div>

      <div className="player" data-start={step === 0 || undefined} data-ended={ended || undefined}>
        <p className="say" aria-live="polite" aria-atomic="true">
          {step > 0 && <span>{current ? `Step ${step} of ${path.length}` : "Result"} </span>}
          {current?.say ?? (ended ? resultOf(example, ending) : example.start)}
        </p>
        <div className="buttons">
          <button
            type="button"
            className="back"
            aria-disabled={step < 2}
            onClick={() => step > 1 && goTo(step - 1, { on: false })}
          >
            Back
          </button>
          <button
            type="button"
            className="main play"
            onClick={() => {
              if (on) stop();
              else if (step === 0 || ended) goTo(1, { on: true });
              else setNow({ ...now, on: true, frozen: false });
            }}
          >
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d={on ? "M3 2h3.5v12H3zM9.5 2H13v12H9.5z" : "M4 1.5v13L14.5 8z"} />
            </svg>
            {on ? "Pause" : ended ? "Replay" : "Play"}
          </button>
          <button type="button" aria-disabled={ended} onClick={() => !ended && goTo(step + 1, { on: false })}>
            Next step
          </button>
        </div>
        {step > example.steps.length && example.endings && (
          <div className="buttons ends" role="group" aria-label="Who is it?">
            {(Object.keys(ENDINGS) as Ending[]).map((one) => (
              <button
                key={one}
                type="button"
                aria-pressed={one === ending}
                onClick={() => goTo(example.steps.length + 1, { ending: one, on: true })}
              >
                {ENDINGS[one]}
              </button>
            ))}
          </div>
        )}
      </div>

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
      {demo && (
        <Link href="/" className="button main">
          Try the demo
        </Link>
      )}
      <Owners />
    </div>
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
            There are no earlier logins to compare with. We let a user's first login in without a code and mark it “no
            history”.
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
