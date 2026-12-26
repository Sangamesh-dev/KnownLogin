import { type FormEvent, type RefObject, useEffect, useRef, useState } from "react";
import { api, ApiError, explain, type Incident, type ScenarioName, type Visitor } from "../api";
import { DecisionLabel, Message, PointsBar, Reasons, useFocusOn } from "../parts";
import { Link } from "../router";
import { country, device, points, why } from "../words";

// In the order we suggest. The first three show the system working, staying quiet, and failing.
const SCENARIOS: { name: ScenarioName; title: string; text: string; order?: string }[] = [
  {
    name: "new_country_known_device",
    title: "New country, known device",
    text: "The usual computer, but in Brazil for the first time.",
    order: "Start here",
  },
  { name: "usual", title: "Usual login", text: "The usual computer, at home in Norway.", order: "Second" },
  {
    name: "copied_device",
    title: "Copied device",
    text: "A thief in the same country who copied the computer's details.",
    order: "Third",
  },
  { name: "new_device_at_home", title: "New device at home", text: "A new phone on the home internet." },
  {
    name: "password_guessing_then_copied_device",
    title: "Password guessing, then copied device",
    text: "The same thief, after five wrong passwords.",
  },
];

export interface Attempt {
  scenario: ScenarioName;
  step: "choose" | "code" | "done" | "locked";
  challenge?: string;
  login?: Incident;
}

interface Props {
  me: Visitor;
  attempt: Attempt;
  setAttempt: (attempt: Attempt) => void;
  restart: () => void;
}

export function TryLogin({ me, attempt, setAttempt, restart }: Props) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [expired, setExpired] = useState(false);
  const result = useRef<HTMLHeadingElement>(null);
  const start = useRef<HTMLButtonElement>(null);
  const [moved, setMoved] = useState(0); // counts the steps, so the focus moves only after an action
  useFocusOn(result, moved);

  async function run(action: () => Promise<Attempt>) {
    if (busy) return;
    setBusy(true);
    setProblem(undefined);
    try {
      setAttempt(await action());
      setMoved((n) => n + 1);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setExpired(true);
      else setProblem(explain(error));
    } finally {
      setBusy(false);
    }
  }

  const logIn = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const { scenario } = attempt;
      try {
        const reply = await api.login(me, scenario);
        const login = await api.incident(reply.login_id);
        return { scenario, login, step: reply.challenge_id ? "code" : "done", challenge: reply.challenge_id };
      } catch (error) {
        if (error instanceof ApiError && error.status === 403) return { scenario, step: "locked" };
        throw error;
      }
    });
  };

  if (expired) {
    return (
      <Message action={<button type="button" onClick={restart}>Start again</button>}>
        Your temporary user was deleted after its hour. Start again with a new one.
      </Message>
    );
  }
  const { login, step } = attempt;
  const next = SCENARIOS[SCENARIOS.findIndex((one) => one.name === attempt.scenario) + 1];
  return (
    <>
      <p className="lead">
        Someone has the right password. Is it really them? Pick a login, and KnownLogin compares it with how this person
        usually logs in.
      </p>
      <div className="try">
        <form className="panel" onSubmit={logIn}>
          <fieldset>
            <legend>
              <h2>Pick a login</h2>
            </legend>
            {SCENARIOS.map((one) => (
              <label key={one.name} className="choice">
                <input
                  type="radio"
                  name="scenario"
                  checked={attempt.scenario === one.name}
                  onChange={() => setAttempt({ scenario: one.name, step: "choose" })}
                />
                <span>
                  <b>{one.title}</b> {one.order && <em>{one.order}</em>}{" "}
                  <small>{one.text}</small>
                </span>
              </label>
            ))}
          </fieldset>
          <dl className="filled">
            <dt>Name</dt>
            <dd className="mono">{me.user}</dd>
            <dt>Password</dt>
            <dd>Filled in, and correct</dd>
          </dl>
          <button type="submit" className="main" aria-disabled={busy} ref={start}>
            {busy ? "Checking" : "Log in"}
          </button>
          {problem && <Message>{problem}</Message>}
        </form>

        <section className="panel" aria-labelledby="result">
          {step === "choose" && <Usual me={me} />}
          {step === "locked" && (
            <>
              <h2 id="result" ref={result} tabIndex={-1}>
                This account is locked
              </h2>
              <p>
                Five wrong codes lock every new login for 15 minutes. That stops guessing, but it also stops the real
                user. You can go on with a new temporary user.
              </p>
              <button type="button" onClick={restart}>
                Use a new temporary user
              </button>
            </>
          )}
          {step === "code" && login && (
            <>
              <h2 id="result" ref={result} tabIndex={-1}>
                Was this you?
              </h2>
              <p>
                <DecisionLabel decision={login.decision} /> A login from {country(login.country)}. {device(login)}.
              </p>
              <PointsBar reasons={login.reasons} score={login.score!} limit={login.threshold} />
              <p>{why(login.reasons)}</p>
              <CodeStep
                challenge={attempt.challenge!}
                done={(locked) =>
                  run(async () =>
                    locked
                      ? { scenario: attempt.scenario, step: "locked" }
                      : { ...attempt, step: "done", login: await api.incident(login.id) },
                  )
                }
              />
            </>
          )}
          {step === "done" && login && (
            <>
              <Result login={login} heading={result} />
              <PointsBar reasons={login.reasons} score={login.score!} limit={login.threshold} />
              <Reasons reasons={login.reasons} score={login.score!} />
            </>
          )}
          {login && (
            <div className="buttons">
              <Link className={step === "done" ? "button main" : "button"} href={`/logins/${login.id}`}>
                See the full incident
              </Link>
              {step === "done" && next && (
                <button
                  type="button"
                  onClick={() => {
                    setAttempt({ scenario: next.name, step: "choose" });
                    start.current?.focus(); // this button disappears
                  }}
                >
                  Next: {next.title}
                </button>
              )}
            </div>
          )}
        </section>
      </div>
    </>
  );
}

function Usual({ me }: { me: Visitor }) {
  return (
    <>
      <h2 id="result">How this person usually logs in</h2>
      <dl className="facts">
        <dt>Country</dt>
        <dd>{country(me.usual.country)}</dd>
        <dt>Device</dt>
        <dd>{device(me.usual)}</dd>
        <dt>Internet provider</dt>
        <dd>
          {me.provider} <small>AS{me.usual.asn}, its network number (ASN)</small>
        </dd>
        <dt>IP address</dt>
        <dd className="mono">{me.usual.ip}</dd>
      </dl>
      <p>
        This was the same in all {me.earlier_logins} earlier logins. Anything new adds points. At {me.threshold} points, we ask
        for a sign-in code.
      </p>
    </>
  );
}

function CodeStep({ challenge, done }: { challenge: string; done: (locked: boolean) => void }) {
  const [code, setCode] = useState("");
  const [shown, setShown] = useState<string | null>();
  const [problem, setProblem] = useState<string>();
  const field = useRef<HTMLInputElement>(null);
  const finish = useRef<HTMLButtonElement>(null);
  const sending = useRef(false);

  useEffect(() => {
    let timer: number;
    let gone = false;
    async function load() {
      let wait = 5;
      try {
        const next = await api.demoCode();
        if (gone) return;
        setShown(next.code);
        wait = next.next_code_in;
      } catch {
        // Tried again below. Entering the code gives the person the real error.
      }
      if (!gone) timer = window.setTimeout(load, wait * 1000 + 200);
    }
    void load();
    return () => {
      gone = true;
      window.clearTimeout(timer);
    };
  }, []);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!/^\d{6}$/.test(code)) {
      setProblem("The code has 6 digits.");
      field.current?.focus();
      return;
    }
    if (sending.current) return; // a second click would use the same code twice
    sending.current = true;
    try {
      await api.enterCode(challenge, code);
      done(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) return done(true);
      const wrong = error instanceof ApiError && error.status === 401;
      setProblem(wrong ? "That code is wrong or too old. Try again, or log in again." : explain(error));
      field.current?.focus();
    } finally {
      sending.current = false;
    }
  }

  return (
    <form className="code-step" onSubmit={send} noValidate>
      <label htmlFor="code">Sign-in code</label>
      <small id="code-help">From an authenticator app. Also called a TOTP or MFA code.</small>
      <div className="buttons">
        <input
          id="code"
          ref={field}
          className="mono"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? "code-problem code-help" : "code-help"}
        />
        <div className="demo-code">
          {shown ? (
            <>
              <span>Demo code</span> <b className="mono big">{shown}</b>
              <button
                type="button"
                onClick={() => {
                  setCode(shown);
                  finish.current?.focus();
                }}
              >
                Fill it in
              </button>
            </>
          ) : (
            <p role="status">
              {shown === null ? "The last code was just used. A new one comes within 30 seconds." : "Loading"}
            </p>
          )}
        </div>
      </div>
      {problem && (
        <p id="code-problem" className="problem" role="alert">
          {problem}
        </p>
      )}
      <button type="submit" className="main" ref={finish}>
        Finish login
      </button>
      <p>Not you? Don't enter the code. This login can't finish without it.</p>
      <small>You see the code only because this is a demo. A thief would have to steal it too.</small>
    </form>
  );
}

function Result({ login, heading }: { login: Incident; heading: RefObject<HTMLHeadingElement | null> }) {
  const missed = login.scenario === "copied_device";
  const said: Record<ScenarioName, [string, string]> = {
    usual: ["Let in, no questions asked", "Nothing was new, so the real user was not bothered."],
    new_country_known_device: [
      "Let in after the code",
      "The country was new, so the password alone was not enough. The right code was entered, so we let this login in.",
    ],
    new_device_at_home: [
      "Let in without a code",
      `Only the phone was new. That gives ${points(login.score!)}, which is below the line.`,
    ],
    copied_device: [
      "We missed this one",
      `The thief got in. They used the same country and the same device details, so only the internet provider and IP address were new. That gives ${points(login.score!)}, and we ask for a code at ${login.threshold}. To the rules, it looks like the real user on another Wi-Fi.`,
    ],
    password_guessing_then_copied_device: [
      "Let in after the code",
      "This time the wrong passwords gave the thief away. You could finish only because the demo gave you the code. A thief without it would be stuck here.",
    ],
  };
  const [title, text] = said[login.scenario!];
  return (
    <>
      <h2 id="result" ref={heading} tabIndex={-1}>
        {title}
      </h2>
      <p>
        <DecisionLabel decision={login.decision} outcome={login.outcome} /> {missed && <span className="label bad">Missed takeover</span>}
      </p>
      <p>{text}</p>
    </>
  );
}
