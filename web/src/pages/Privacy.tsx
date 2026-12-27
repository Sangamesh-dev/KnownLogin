import { useEffect, useState } from "react";
import { api, explain, type Limits } from "../api";

/** Everything here describes what the code does. tests/test_privacy.py checks the numbers and the cookies. */
export function Privacy() {
  const [limits, setLimits] = useState<Limits>();
  const [problem, setProblem] = useState<string>();
  useEffect(() => {
    api.limits().then(setLimits, (error: unknown) => setProblem(explain(error)));
  }, []);
  if (problem) return <p role="alert">{problem}</p>;
  if (!limits) return <p className="loading" role="status">Loading</p>;

  return (
    <div className="privacy">
      <p className="lead">
        KnownLogin compares each login with your earlier ones, so it has to keep some data about you. It was designed with
        GDPR principles in mind. It is a demo project, and no lawyer has checked it.
      </p>

      <section>
        <h2>What is stored, why and for how long</h2>
        <div className="panel">
          <table className="connections stored">
            <thead>
              <tr>
                <th scope="col">What</th>
                <th scope="col">Why</th>
                <th scope="col">How long</th>
              </tr>
            </thead>
            <tbody>
              {stored(limits).map(([what, why, long]) => (
                <tr key={what}>
                  <th scope="row">{what}</th>
                  <td>{why}</td>
                  <td>{long}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          We never store your password, a code or the name someone typed wrong. If the owner makes a backup, deleted data
          stays in it until the backup is deleted too.
        </p>
      </section>

      <section>
        <h2>Why old logins are deleted</h2>
        <p>
          We delete each login after {limits.login_days} days, so that we hold less about you. This has a price: a country or
          device you last used before that counts as new again, and we may ask you for a code. If you have logged in before
          and no login is left, we always ask.
        </p>
      </section>

      <section>
        <h2>Who can see it</h2>
        <ul className="plain">
          <li>You can download your own data.</li>
          <li>Analysts can see all logins, because they look for stolen accounts.</li>
          <li>The owner of this service runs the database and can see what is in it.</li>
          <li>Nobody else. We use no analytics, no ads and no outside services. We look up the country of an IP address in a file on our own server.</li>
        </ul>
      </section>

      <section>
        <h2>What demo visitors leave behind</h2>
        <p>
          The demo makes a temporary user for you. Its logins use invented addresses and devices, not yours. Your real IP
          address is used only to count requests: we keep a hash of it for a minute. After an hour the user, its logins and
          your notes are deleted. Please do not write real names in a note.
        </p>
      </section>

      <section>
        <h2>Cookies</h2>
        <div className="panel">
          <table className="connections stored">
            <thead>
              <tr>
                <th scope="col">Cookie</th>
                <th scope="col">What it is for</th>
                <th scope="col">How long</th>
              </tr>
            </thead>
            <tbody>
              {COOKIES.map(([name, use, long]) => (
                <tr key={name}>
                  <th scope="row" className="mono">{name}</th>
                  <td>{use}</td>
                  <td>{long}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          You see no cookie banner because we have nothing to ask you. The site cannot work without these cookies, and none of them follows
          you. If you choose light or dark mode, your browser remembers that one word. It is not sent to us.
        </p>
      </section>

      <section>
        <h2>What you can do</h2>
        <ul className="plain">
          <li>With an account, you can download your data, delete your account or sign out everywhere on the page “Your account”.</li>
          <li>Analysts cannot delete themselves, so that nobody can erase who gave a verdict. The owner can remove them.</li>
          <li>
            A program decides if you need a code. If you think it is wrong, ask the owner of this service, and a person will
            look at it. For this demo, use the GitHub link below.
          </li>
        </ul>
      </section>
    </div>
  );
}

const stored = ({ login_days, log_days }: Limits) => [
  [
    "Your account: name, role, date, whether you ever logged in, a hash of the password and the encrypted authenticator secret",
    "To log you in",
    "Until the account is deleted",
  ],
  [
    "Each login: time, IP address, country, internet provider, device, system, browser, how much of it was new, points, what we decided and why, and an analyst's verdict",
    "To compare your next login with it",
    `${login_days} days`,
  ],
  ["Tries with a name that does not exist: the same, but not the name", "To notice password guessing", `${login_days} days`],
  [
    "What analysts decided: who, when, which verdict and a note",
    "So that others can check it",
    `${log_days} days. If you delete your account, the note and the link to you go at once`,
  ],
  ["Times of wrong codes", "To stop people who guess codes", "Until the next right code, or until the account is deleted"],
  ["Your session, and a login that waits for a code", "To keep you signed in", "30 minutes, and 5 minutes for the code"],
  ["A hash of your IP address and of the name, with a count", "To stop floods of requests", "1 minute"],
  ["A log of requests: time, kind of page and result. It names nobody", "To see attacks and faults", "About 2 weeks"],
] as const;

const COOKIES = [
  ["__Host-session", "Keeps you signed in", "30 minutes"],
  ["__Host-challenge", "Ties the code to the browser that asked for it", "5 minutes"],
  ["__Host-visitor", "Only in the demo: finds your temporary user again", "1 hour"],
] as const;
