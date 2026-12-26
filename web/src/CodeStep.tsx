import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, explain } from "./api";

/** The second step of a login: a code from the authenticator app. */
export function CodeStep({ challenge, demo, done }: {
  challenge: string;
  demo?: boolean;
  done: (locked: boolean) => void;
}) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string>();
  const field = useRef<HTMLInputElement>(null);
  const finish = useRef<HTMLButtonElement>(null);
  const sending = useRef(false);

  const fillIn = (given: string) => {
    setCode(given);
    finish.current?.focus();
  };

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
        {demo && <DemoCode use={fillIn} />}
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
      {demo && <small>You see the code only because this is a demo. A thief would have to steal it too.</small>}
    </form>
  );
}

/** Only in the demo: the server gives a visitor the code of their own invented user. */
function DemoCode({ use }: { use: (code: string) => void }) {
  const [shown, setShown] = useState<string | null>();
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

  return (
    <div className="demo-code">
      {shown ? (
        <>
          <span>Demo code</span> <b className="mono big">{shown}</b>
          <button type="button" onClick={() => use(shown)}>
            Fill it in
          </button>
        </>
      ) : (
        <p role="status">
          {shown === null ? "The last code was just used. A new one comes within 30 seconds." : "Loading"}
        </p>
      )}
    </div>
  );
}
