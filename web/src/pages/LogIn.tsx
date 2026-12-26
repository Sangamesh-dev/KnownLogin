import { type FormEvent, useRef, useState } from "react";
import { api, ApiError, explain } from "../api";
import { CodeStep } from "../CodeStep";
import { useFocusOn } from "../parts";

type Step = "password" | "locked" | { challenge: string };

/** Normal mode. The server decides if a code is needed and never says why, because a thief could read it. */
export function LogIn({ done }: { done: () => void }) {
  const [step, setStep] = useState<Step>("password");
  const [moved, setMoved] = useState(0); // the focus moves only after an action
  const [problem, setProblem] = useState<string>();
  const [busy, setBusy] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const name = useRef<HTMLInputElement>(null);
  const password = useRef<HTMLInputElement>(null);
  useFocusOn(title, moved);

  function show(next: Step) {
    setProblem(undefined);
    setStep(next);
    setMoved((n) => n + 1);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const empty = [name, password].find((field) => !field.current!.value.trim());
    if (empty) {
      setProblem("Enter your name and your password.");
      empty.current!.focus();
      return;
    }
    setBusy(true);
    try {
      const reply = await api.passwordLogin(name.current!.value, password.current!.value);
      if (reply.challenge_id) show({ challenge: reply.challenge_id });
      else done();
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) return show("locked");
      const wrong = error instanceof ApiError && [401, 422].includes(error.status);
      setProblem(wrong ? "Wrong name or password." : explain(error));
      password.current!.value = "";
      password.current!.focus();
    } finally {
      setBusy(false);
    }
  }

  const back = (
    <button type="button" onClick={() => show("password")}>
      Back to login
    </button>
  );
  return (
    <section className="panel log-in" aria-labelledby="step">
      {step === "password" ? (
        <form onSubmit={send} noValidate>
          <h2 id="step" ref={title} tabIndex={-1}>
            Name and password
          </h2>
          <label htmlFor="name">Name</label>
          <input
            id="name"
            ref={name}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={100}
            aria-describedby={problem ? "log-in-problem" : undefined}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            ref={password}
            type="password"
            autoComplete="current-password"
            maxLength={200}
            aria-describedby={problem ? "log-in-problem" : undefined}
          />
          {problem && (
            <p id="log-in-problem" className="problem" role="alert">
              {problem}
            </p>
          )}
          <button type="submit" className="main" aria-disabled={busy}>
            {busy ? "Checking" : "Log in"}
          </button>
        </form>
      ) : step === "locked" ? (
        <>
          <h2 id="step" ref={title} tabIndex={-1}>
            This account is locked for now
          </h2>
          <p>
            Someone entered five wrong codes, so new logins are locked for up to 15 minutes. That stops guessing, but it
            also stops the real user. Try again later, or ask an analyst to unlock it.
          </p>
          {back}
        </>
      ) : (
        <>
          <h2 id="step" ref={title} tabIndex={-1}>
            Was this you?
          </h2>
          <p>The password was right. We need one more step to be sure that it is you.</p>
          <CodeStep challenge={step.challenge} done={(locked) => (locked ? show("locked") : done())} />
          {back}
        </>
      )}
    </section>
  );
}
