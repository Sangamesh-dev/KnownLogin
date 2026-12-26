import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, explain, type Visitor } from "./api";
import { Logins } from "./pages/Logins";
import { TryLogin, type Attempt } from "./pages/TryLogin";
import { Message } from "./parts";
import { Link, useAddress } from "./router";

const PAGES = [
  ["/", "Try a login"],
  ["/logins", "Live logins"],
  ["/results", "Model results"],
] as const;

export function App() {
  const address = useAddress();
  const incident = /^\/logins\/([1-9]\d*)$/.exec(address)?.[1];
  const page = incident ? "/logins" : address;
  const title = PAGES.find(([path]) => path === page)?.[1] ?? "Page not found";

  const [demo, setDemo] = useState<boolean>();
  const [me, setMe] = useState<Visitor>();
  const [problem, setProblem] = useState<string>();
  const [attempt, setAttempt] = useState<Attempt>({ scenario: "new_country_known_device", step: "choose" });

  const heading = useRef<HTMLHeadingElement>(null);
  const start = useCallback(async (fresh: boolean) => {
    setProblem(undefined);
    setDemo(undefined); // nothing of the old user may be used while the new one is made
    try {
      const mode = await api.mode();
      if (mode.demo) {
        setMe((!fresh && (await api.sameVisitor())) || (await api.newVisitor()));
        setAttempt({ scenario: "new_country_known_device", step: "choose" });
      }
      setDemo(mode.demo);
    } catch (error) {
      setProblem(explain(error));
    }
  }, []);
  useEffect(() => void start(false), [start]);

  // On a new page, start reading at its title. Not on the first load, and not for the panel.
  const lastPage = useRef(page);
  useEffect(() => {
    if (!incident) document.title = `${title} - KnownLogin`;
    if (lastPage.current === page) return;
    lastPage.current = page;
    window.scrollTo(0, 0);
    if (!incident) heading.current?.focus();
  }, [page, title, incident]);

  function startAgain(fresh: boolean) {
    heading.current?.focus(); // the button that was used disappears
    void start(fresh);
  }

  let content: ReactNode;
  if (problem) {
    content = (
      <Message action={<button type="button" onClick={() => startAgain(false)}>Try again</button>}>{problem}</Message>
    );
  } else if (demo === undefined) {
    content = <p role="status">Loading</p>;
  } else if (!demo || !me) {
    content = <p>The login page for normal mode is not built yet.</p>;
  } else if (page === "/") {
    content = <TryLogin me={me} attempt={attempt} setAttempt={setAttempt} restart={() => startAgain(true)} />;
  } else if (page === "/logins") {
    content = (
      <Logins
        key={me.user}
        me={me}
        open={incident ? Number(incident) : undefined}
        heading={heading}
        restart={() => startAgain(true)}
      />
    );
  } else if (page === "/results") {
    content = <p>This page comes next, after the design is approved.</p>;
  } else {
    content = <p>There is no page at this address.</p>;
  }

  return (
    <div className="app">
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <header className="side">
        <p className="brand">KnownLogin</p>
        <nav aria-label="Pages">
          {PAGES.map(([path, name]) => (
            <Link key={path} href={path} aria-current={path === page ? "page" : undefined}>
              {name}
            </Link>
          ))}
        </nav>
        {demo && <p className="demo-data">Demo data</p>}
      </header>
      <div className="page">
        <main id="main" tabIndex={-1}>
          <h1 ref={heading} tabIndex={-1}>
            {title}
          </h1>
          {content}
        </main>
        <footer>
          <p>
            Built by Sangamesh Dandin. <a href="https://github.com/Sangamesh-dev">GitHub</a>{" "}
            <a href="https://sangamesh-dev.github.io">Website</a>
          </p>
          <p>The research data is synthesized and the demo users are invented.</p>
        </footer>
      </div>
    </div>
  );
}
