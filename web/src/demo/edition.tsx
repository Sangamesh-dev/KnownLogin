import { useEffect, useRef, useState } from "react";
import type { BrowserDemo } from "../edition";
import { Link } from "../router";
import "./demo.css";

const CODE = "https://github.com/Sangamesh-dev/KnownLogin";
const NOTE_SECONDS = 4;

/** Always in view: what this is, why it is not the real thing, and a way to start again. */
function Label({ reset }: { reset: () => Promise<void> }) {
  const [note, setNote] = useState("");
  const about = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!note) return;
    const timer = window.setTimeout(() => setNote(""), NOTE_SECONDS * 1000);
    return () => window.clearTimeout(timer);
  }, [note]);

  async function startAgain() {
    setNote(""); // so that a second reset is read out too
    await reset();
    setNote("Demo reset");
  }

  return (
    <aside className="browser-demo" aria-label="About this demo">
      <button type="button" className="what" popoverTarget="about-demo">
        <span>
          <b>Browser demo.</b> No server or real accounts.
        </span>
      </button>
      <button type="button" onClick={startAgain}>
        Reset demo
      </button>
      <p className="note" role="status">
        {note}
      </p>
      <div
        id="about-demo"
        popover="auto"
        role="dialog"
        aria-labelledby="about-demo-title"
        onToggle={(event) => event.newState === "open" && about.current?.focus()}
      >
        <h2 id="about-demo-title" ref={about} tabIndex={-1}>
          About this demo
        </h2>
        <p>
          This page simulates KnownLogin in your browser. It uses the same rules and the same cutoff as the full app. The
          people and their logins are invented, and a reload clears what you did.
        </p>
        <p>
          The sign-in code is invented in the page too, so nothing is really protected here. The real checks happen on a
          server. They are in the full app, which you can run yourself: <a href={CODE}>KnownLogin on GitHub</a>.
        </p>
        <button type="button" popoverTarget="about-demo" popoverTargetAction="hide">
          Close
        </button>
      </div>
    </aside>
  );
}

export const browserDemo: BrowserDemo = {
  Label,
  intro: (
    <div className="intro">
      <p className="tagline">A stolen password shouldn't be enough.</p>
      <p>KnownLogin compares each login with how that person usually logs in, and asks for a code when too much is new.</p>
      <p>
        <Link href="/how-it-works">See how it works</Link> <a href={CODE}>View the code</a>
      </p>
    </div>
  ),
  aboutFullApp: (
    <p className="lead">
      This describes the full app. The browser demo has no server, Redis or Postgres: your browser adds up the points itself,
      with the same rules.
    </p>
  ),
  noSuchLogin: "There is no such login here. Your own logins are gone after a reload or a reset.",
};
