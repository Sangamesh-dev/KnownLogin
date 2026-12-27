import logoDark from "../../docs/brand/knownlogin-logo-dark.svg";
import logoLight from "../../docs/brand/knownlogin-logo-light.svg";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type Account, api, ApiError, explain, type Reader, type Visitor } from "./api";
import { browserDemo } from "./edition";
import { Account as AccountPage } from "./pages/Account";
import { HowItWorks, TABS } from "./pages/HowItWorks";
import { LogIn } from "./pages/LogIn";
import { Logins } from "./pages/Logins";
import { NotFound } from "./pages/NotFound";
import { Privacy } from "./pages/Privacy";
import { Results } from "./pages/Results";
import { TryLogin, type Attempt } from "./pages/TryLogin";
import { Message } from "./parts";
import { go, Link, useAddress } from "./router";
import { ThemeButton } from "./ThemeButton";

const ANALYST_PAGES: [path: string, title: string][] = [
  ["/how-it-works", "How it works"],
  ["/logins", "Live logins"],
  ["/results", "Model results"],
];

export function App() {
  const address = useAddress();
  const incident = /^\/logins\/([1-9]\d*)$/.exec(address)?.[1];
  const tab = TABS.find(([path]) => path === address)?.[1];
  const page = incident ? "/logins" : tab ? "/how-it-works" : address;

  const [demo, setDemo] = useState<boolean>(); // unknown until the server says it
  const [ready, setReady] = useState(false);
  const [me, setMe] = useState<Visitor>(); // demo mode
  const [account, setAccount] = useState<Account>(); // normal mode, while someone is signed in
  const [ended, setEnded] = useState(false); // the hour of a demo user or the 30 minutes of a session
  const [problem, setProblem] = useState<string>();
  const [notice, setNotice] = useState<string>(); // why nobody is signed in any more
  const [attempt, setAttempt] = useState<Attempt>({ scenario: "new_country_known_device", step: "choose" });

  const pages = useMemo((): [string, string][] => {
    if (demo !== false) return [["/", "Try a login"], ...ANALYST_PAGES];
    return account ? [["/", "Your account"], ...(account.role === "analyst" ? ANALYST_PAGES : [])] : [];
  }, [demo, account]);
  const logInFirst = demo === false && !account;
  const privacy = page === "/privacy"; // for everyone, also when nobody is signed in
  const unknown = page !== "/" && !privacy && !ANALYST_PAGES.some(([path]) => path === page);
  const title = unknown ? "Page not found" : privacy ? "Privacy" : logInFirst ? "Log in" : (pages.find(([path]) => path === page)?.[1] ?? "Page not found");

  // On a small screen the panel takes the whole page. Without this, the menu would show first and then disappear.
  const opensPanel = Boolean(incident) && !problem && !ended && (!ready || pages.some(([path]) => path === "/logins"));

  const reader = useMemo((): Reader | undefined => {
    if (demo && me) return { user: me.user, csrf_token: me.csrf_token, demo: me };
    return account && { user: account.name, csrf_token: account.csrf_token };
  }, [demo, me, account]);

  const heading = useRef<HTMLHeadingElement>(null);
  const start = useCallback(async (fresh: boolean) => {
    setProblem(undefined);
    setEnded(false);
    setAccount(undefined);
    setReady(false); // nothing of the old user may be used while the new one is made
    try {
      const mode = await api.mode();
      setDemo(mode.demo);
      if (mode.demo) {
        setMe((!fresh && (await api.sameVisitor())) || (await api.newVisitor()));
        setAttempt({ scenario: "new_country_known_device", step: "choose" });
      } else {
        const found = await api.account().catch((error: unknown) => {
          if (error instanceof ApiError && error.status === 401) return undefined; // nobody is signed in
          throw error;
        });
        setAccount(found);
      }
      setReady(true);
    } catch (error) {
      setProblem(explain(error));
    }
  }, []);
  useEffect(() => void start(false), [start]);

  // On a new page, start reading at its title. Not on the first load, and not for the panel.
  const lastPage = useRef(page);
  useEffect(() => {
    if (!incident) document.title = `${tab && tab !== TABS[0]![1] ? `${tab} - ` : ""}${title} - KnownLogin`;
    if (lastPage.current === page) return;
    lastPage.current = page;
    window.scrollTo(0, 0);
    if (!incident) heading.current?.focus();
  }, [page, title, tab, incident]);

  function startAgain(fresh: boolean) {
    heading.current?.focus(); // the button that was used disappears
    void start(fresh);
  }

  const end = useCallback(() => setEnded(true), []);

  async function reset() {
    go("/");
    heading.current?.focus();
    await start(true);
  }

  async function signedIn() {
    heading.current?.focus();
    setNotice(undefined);
    await start(false);
  }

  async function logOut() {
    try {
      await api.logOut(account!.csrf_token);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) return setProblem(explain(error));
    }
    go("/");
    startAgain(false);
  }

  function left(notice: string) {
    setNotice(notice);
    startAgain(false);
  }

  let content: ReactNode;
  if (unknown) {
    content = <NotFound demo={demo !== false} />;
  } else if (privacy) {
    content = <Privacy />;
  } else if (problem) {
    content = (
      <Message action={<button type="button" onClick={() => startAgain(false)}>Try again</button>}>{problem}</Message>
    );
  } else if (!ready) {
    content = <p className="loading" role="status">Loading</p>;
  } else if (ended) {
    content = (
      <Message action={<button type="button" onClick={() => startAgain(Boolean(demo))}>{demo ? "Start again" : "Log in again"}</button>}>
        {demo
          ? "Your temporary user and its logins were deleted after an hour. Start again with a new one."
          : "You are signed out. A login lasts 30 minutes. A takeover verdict or signing out everywhere ends it early."}
      </Message>
    );
  } else if (logInFirst) {
    content = (
      <>
        {notice && <p role="status">{notice}</p>}
        <LogIn done={signedIn} />
      </>
    );
  } else if (demo && me && page === "/") {
    content = <TryLogin me={me} attempt={attempt} setAttempt={setAttempt} restart={() => startAgain(true)} />;
  } else if (account && page === "/") {
    content = <AccountPage me={account} left={left} expired={end} />;
  } else if (page === "/how-it-works" && pages.some(([path]) => path === page)) {
    content = <HowItWorks demo={Boolean(demo)} address={address} />;
  } else if (reader && pages.some(([path]) => path === page)) {
    content =
      page === "/logins" ? (
        <Logins key={reader.user} me={reader} open={incident ? Number(incident) : undefined} heading={heading} expired={end} />
      ) : (
        <Results expired={end} />
      );
  } else {
    content = <p>Only analysts can see this page.</p>;
  }

  return (
    <div className="app" data-panel={opensPanel ? "" : undefined}>
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <header className="side">
        <div className="top">
          {/* The style sheet shows the one for the theme, and hides the other from everyone. */}
          <p className="brand">
            <img className="on-light" src={logoLight} alt="KnownLogin" width="154" height="28" />
            <img className="on-dark" src={logoDark} alt="KnownLogin" width="154" height="28" />
          </p>
          <ThemeButton />
        </div>
        {pages.length > 1 && (
          <nav aria-label="Pages">
            {pages.map(([path, name]) => (
              <Link key={path} href={path} aria-current={path === page ? "page" : undefined}>
                {name}
              </Link>
            ))}
          </nav>
        )}
        {demo && !browserDemo && <p className="demo-data">Demo data</p>}
        {account && !ended && (
          <div className="who">
            <span className="name">{account.name}</span>
            <button type="button" onClick={logOut}>
              Log out
            </button>
          </div>
        )}
      </header>
      {browserDemo && <browserDemo.Label reset={reset} />}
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
            <a href="https://sangamesh.is-a.dev/">Website</a> <Link href="/privacy">Privacy</Link>
          </p>
          <p>The research data is synthesized and the demo users are invented.</p>
        </footer>
      </div>
    </div>
  );
}
