import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { type Account as Me, api, ApiError, explain } from "../api";

/** Normal mode. `left` runs when this person is no longer signed in, with what to tell them. */
export function Account({ me, left, expired }: { me: Me; left: (notice: string) => void; expired: () => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const analyst = me.role === "analyst";

  async function signOutEverywhere() {
    if (busy) return;
    setBusy(true);
    setProblem(undefined);
    try {
      await api.signOutEverywhere(me.csrf_token);
      left("You are signed out on every device.");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return expired();
      setProblem(explain(error));
      setBusy(false);
    }
  }

  async function download(password: string, code: string) {
    const data = await api.download(password, code, me.csrf_token);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    link.download = "knownlogin-data.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  }

  return (
    <div className="account">
      <section className="panel log-in">
        <p>
          You are signed in as <b className="name">{me.name}</b>.
        </p>
        <p>
          {analyst
            ? "You are an analyst. You can investigate logins and judge them under Live logins."
            : "We compare each login with how you usually log in. If too much is new, we ask for a code."}
        </p>
      </section>
      <section className="panel log-in">
        <h2>Sign out everywhere</h2>
        <p>Ends all your sessions, on this device and on every other one.</p>
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
        <button type="button" aria-disabled={busy} onClick={signOutEverywhere}>
          Sign out everywhere
        </button>
      </section>
      <Proven title="Download my data" done="The download has started." send={download} expired={expired}>
        <p>A JSON file with your account and your logins. It says in words why a login needed a code, but not how many points it had.</p>
      </Proven>
      {analyst ? (
        <section className="panel log-in">
          <h2>Delete my account</h2>
          <p>
            Analysts cannot do this themselves. Otherwise someone could give a false verdict and then erase who gave it. Ask
            the owner of this service to remove you.
          </p>
        </section>
      ) : (
        <Proven
          title="Delete my account"
          final
          send={async (password, code) => {
            await api.deleteAccount(password, code, me.csrf_token);
            left("Your account and its logins were deleted.");
          }}
          expired={expired}
        >
          <p>Deletes your account and all its logins at once. Nobody can undo this.</p>
        </Proven>
      )}
    </div>
  );
}

/** Something that needs the password and a code again. The fields appear after the first click. */
function Proven({ title, done, final, send, expired, children }: {
  title: string;
  done?: string;
  final?: boolean;
  send: (password: string, code: string) => Promise<void>;
  expired: () => void;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [said, setSaid] = useState("");
  const id = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const password = useRef<HTMLInputElement>(null);
  const code = useRef<HTMLInputElement>(null);
  const moved = useRef(false); // not at the first load
  useEffect(() => {
    if (moved.current) (open ? password : opener).current?.focus();
    moved.current = false;
  }, [open]);

  function show(next: boolean) {
    moved.current = true;
    setProblem(undefined);
    setSaid("");
    setOpen(next);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!password.current!.value || !/^\d{6}$/.test(code.current!.value)) {
      setProblem("Enter your password and the 6 digits of the code.");
      (password.current!.value ? code : password).current!.focus();
      return;
    }
    setBusy(true);
    setProblem(undefined);
    try {
      await send(password.current!.value, code.current!.value);
      if (!done) return; // the page is gone
      show(false);
      setSaid(done);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : undefined;
      if (status === 401) return expired();
      setProblem(PROBLEMS[status ?? 0] ?? explain(error));
      if (status === 400) code.current!.value = "";
      password.current!.focus();
    }
    setBusy(false);
  }

  const described = problem ? `${id}-problem` : undefined;
  return (
    <section className="panel log-in" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{title}</h2>
      {children}
      {open ? (
        <form onSubmit={submit} noValidate>
          <label htmlFor={`${id}-password`}>Password</label>
          <input id={`${id}-password`} ref={password} type="password" autoComplete="current-password" maxLength={200} aria-describedby={described} />
          <label htmlFor={`${id}-code`}>Code from your authenticator app</label>
          <input
            id={`${id}-code`}
            ref={code}
            className="mono"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            aria-describedby={described}
          />
          {problem && (
            <p id={`${id}-problem`} className="problem" role="alert">
              {problem}
            </p>
          )}
          <div className="buttons">
            <button type="submit" className="main" aria-disabled={busy}>
              {busy ? "Checking" : final ? "Delete it for good" : "Download"}
            </button>
            <button type="button" onClick={() => show(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <button type="button" ref={opener} onClick={() => show(true)}>
          {title}
        </button>
      )}
      <p role="status" className={said ? undefined : "hidden"}>
        {said}
      </p>
    </section>
  );
}

const PROBLEMS: Record<number, string> = {
  400: "Wrong password or code. Each code works only once, so wait for the next one if you just used it.",
  403: "Too many wrong codes. Wait 15 minutes, then try again.",
  409: "Many accounts were deleted in the last hour, so deleting is paused to protect everyone. Your account was not deleted. Try again in an hour.",
};
