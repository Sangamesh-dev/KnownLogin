import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, explain, type Field, type Incident, type LoginRow, type Reader, type Verdict } from "../api";
import { browserDemo } from "../edition";
import { CopyButton, DecisionLabel, Message, PointsBar, Reasons, VerdictLabel, useFocusOn } from "../parts";
import { WhatIf } from "../WhatIf";
import { country, deviceType, ending, localHours, time, VERDICTS } from "../words";

const WAITING_SECONDS = 5;

interface Props {
  id: number;
  row?: LoginRow; // the same login in the table, if it is on this page
  me: Reader;
  close: () => void;
  loaded: (login: Incident) => void;
  changed: () => void;
  expired: () => void;
}

export function Investigation({ id, row, me, close, loaded, changed, expired }: Props) {
  const [answer, setAnswer] = useState<Incident>();
  const [problem, setProblem] = useState<string>();
  const title = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLElement>(null);
  useFocusOn(title, id);
  useEffect(() => {
    // On small screens the panel takes the place of the table, so start at its top.
    if (getComputedStyle(panel.current!).position !== "fixed") window.scrollTo(0, 0);
  }, [id]);

  const load = useCallback(async () => {
    try {
      const found = await api.incident(id);
      setAnswer(found);
      setProblem(undefined); // not before the answer, or the same message would be read out at every try
      loaded(found);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (error.status === 401) expired();
      else if (error.status === 404 || error.status === 422)
        setProblem(
          me.demo
            ? (browserDemo?.noSuchLogin ?? "There is no such login here. It may belong to another visitor, or it was deleted after an hour.")
            : "There is no such login.",
        );
      else setProblem(explain(error));
    }
  }, [id, me.demo, loaded, expired]);
  useEffect(() => {
    setAnswer(undefined);
    setProblem(undefined);
    void load();
    document.title = `Incident ${id} - KnownLogin`;
  }, [id, load]);

  // How the login ended comes from the row, so that the panel and the table can never differ. If the
  // table was newer, ask again for the rest.
  const login = answer && row?.id === answer.id ? { ...answer, decision: row.decision, outcome: row.outcome, verdict: row.verdict } : answer;
  const behind = login?.outcome !== answer?.outcome || login?.verdict !== answer?.verdict;
  useEffect(() => {
    if (behind) void load();
  }, [behind, load]);
  const waiting = login?.outcome === "waiting_for_code";
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => document.hidden || void load(), WAITING_SECONDS * 1000);
    return () => window.clearInterval(timer);
  }, [waiting, load]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) close();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  return (
    <aside className="investigation" ref={panel} aria-labelledby="incident">
      <header>
        <h2 id="incident" ref={title} tabIndex={-1}>
          Incident {id}
        </h2>
        {me.demo && <p className="demo-data">Demo data</p>}
        <button type="button" onClick={close}>
          Close
        </button>
      </header>
      {problem && <Message action={<button type="button" onClick={load}>Try again</button>}>{problem}</Message>}
      {!login && !problem && <p className="loading" role="status">Loading</p>}
      {login && login.id === id && (
        <>
          <Decided login={login} />
          <Compared login={login} />
          <Timeline login={login} me={me} />
          {login.score !== null && (
            <section>
              <h3>What if the cutoff were different?</h3>
              <WhatIf key={id} login={login} expired={expired} />
            </section>
          )}
          <Judge
            key={id}
            login={login}
            me={me}
            judged={() => {
              void load();
              changed();
            }}
            expired={expired}
          />
        </>
      )}
    </aside>
  );
}

function Decided({ login }: { login: Incident }) {
  return (
    <section>
      <p>
        <DecisionLabel decision={login.decision} outcome={login.outcome} /> {login.verdict && <VerdictLabel verdict={login.verdict} />}{" "}
        {login.sample && <span className="label">Sample data</span>}
      </p>
      <p>
        <b className="name">{login.user ?? "No such user"}</b>, <span className="mono">{time(login.at)}</span>. {ending(login)}
      </p>
      {login.locked_until && (
        <p>
          <b>Locked until {time(login.locked_until)}.</b> {login.own ? "Another analyst can unlock it." : "You can unlock the account below."}
        </p>
      )}
      {login.score === null ? (
        <p>This login has no score. Only logins with the right password get one.</p>
      ) : (
        <>
          <PointsBar reasons={login.reasons} score={login.score} limit={login.threshold} />
          {login.role === "analyst" && <p>This is an analyst, and analysts always need a code.</p>}
          {login.no_history && (
            <p>
              {login.decision === "allow"
                ? "This was the first login ever, so there was nothing to compare it with. We cannot judge it."
                : "There were no earlier logins to compare it with. We cannot judge it."}
              {login.decision !== "allow" &&
                login.role === "user" &&
                " Only the first login of a new account gets in without a code."}
            </p>
          )}
          <h3>Rules that fired</h3>
          <Reasons reasons={login.reasons} score={login.score} codes />
        </>
      )}
    </section>
  );
}

const ROWS: [field: Field, name: ReactNode, isNew: (features: Record<string, number | null>) => boolean][] = [
  ["country", "Country", (f) => f.country_share === 0],
  ["device", "Device", (f) => f.new_device_type === 1],
  ["os", "Operating system", (f) => f.new_os === 1],
  ["browser", "Browser", (f) => f.browser_share === 0],
  ["asn", <>Internet provider <small>network number, ASN</small></>, (f) => f.asn_share === 0],
  ["ip", "IP address", (f) => f.new_ip === 1],
  ["part_of_day_utc", <>Time of day <small>your time</small></>, () => false],
];

/** The words, and technical details to show small below them. */
function show(login: Incident, field: Field, value: string | number | null): [words: string, small?: string] {
  if (value === null) return ["Unknown"];
  const text = String(value);
  if (field === "country") return [country(text)];
  if (field === "device") return [deviceType(text)];
  if (field === "part_of_day_utc") return [localHours(text, login.at), `${text} UTC`];
  if (field !== "asn") return [text];
  const name = login.providers[text];
  return name ? [name, `AS${text}`] : [`AS${text}`];
}

function Compared({ login }: { login: Incident }) {
  const mono = (field: Field) => (["ip", "part_of_day_utc"].includes(field) ? "mono" : undefined);
  const unusualHour = login.reasons.some((reason) => reason.code === "UNUSUAL_HOUR");
  return (
    <section>
      <h3>Usually, and this login</h3>
      {login.earlier_logins === 0 ? (
        <p>There are no earlier logins to compare with.</p>
      ) : (
        <p>
          Compared with {login.earlier_logins === 1 ? "1 earlier login that counts" : `${login.earlier_logins} earlier logins that count`}{" "}
          as usual.
        </p>
      )}
      <table className="compared">
        <thead>
          <tr>
            <td />
            <th scope="col">Usually</th>
            <th scope="col">This login</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([field, name, isNew]) => {
            const { usual, this_login } = login.compared[field];
            const marked = login.features && isNew(login.features);
            const odd = field === "part_of_day_utc" && unusualHour;
            const [words, small] = show(login, field, this_login);
            return (
              <tr key={field} className={marked || odd ? "new" : undefined}>
                <th scope="row">{name}</th>
                <td className={mono(field)}>
                  {usual.length === 0
                    ? "Nothing yet"
                    : field === "part_of_day_utc" && usual.length === 4
                    ? <span className="words">All day</span>
                    : usual.map((one) => {
                        const [words, small] = show(login, field, one.value);
                        return (
                          <span key={one.value}>
                            {words} {small && <small className="mono">{small}</small>}
                            {field === "ip" && <CopyButton text={words} name="IP address" />}
                          </span>
                        );
                      })}
                </td>
                <td className={mono(field)}>
                  {words} {field === "ip" && this_login !== null && <><CopyButton text={words} name="IP address" /> </>}
                  {marked && <span className="mark">New</span>}
                  {odd && <span className="mark">Unusual</span>} {small && <small className="mono">{small}</small>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

/** Who did it, as this reader knows them. */
const by = (analyst: string, me: Reader) => (analyst === (me.demo ? `${me.user}-analyst` : me.user) ? "you" : analyst);

function Timeline({ login, me }: { login: Incident; me: Reader }) {
  const tries = login.wrong_passwords_before;
  const events: [at: string, text: ReactNode][] = [];
  if (login.last_usual_login) events.push([login.last_usual_login, "Last usual login before this one"]);
  if (tries.count > 0 && tries.first && tries.last) {
    events.push([
      tries.first,
      <>
        {tries.count === 1 ? "1 wrong password" : `${tries.count} wrong passwords`}
        {tries.count > 1 && (
          <>
            , the last at <span className="mono">{time(tries.last)}</span>
          </>
        )}
      </>,
    ]);
  }
  events.push([
    login.at,
    login.outcome === "wrong_password"
      ? "Wrong password"
      : login.decision === "allow"
        ? "Right password. Let in"
        : login.decision === "challenge"
          ? "Right password. We asked for a sign-in code"
          : "Right password or code, but the account was locked",
  ]);
  if (login.completed_at && login.decision === "challenge") events.push([login.completed_at, "Right code. Let in"]);
  for (const entry of login.log) {
    const who = by(entry.analyst, me);
    events.push([
      entry.at,
      entry.action === "unlock" ? `Account unlocked by ${who}` : `Marked as ${VERDICTS[entry.new_verdict!].toLowerCase()} by ${who}`,
    ]);
  }
  events.sort(([a], [b]) => Date.parse(a) - Date.parse(b));
  return (
    <section>
      <h3>Timeline</h3>
      <ol className="timeline">
        {events.map(([at, text], index) => (
          <li key={index}>
            <time className="mono" dateTime={at}>
              {time(at)}
            </time>
            <span>{text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

const DEMO_NOTE = "Marked during the demo"; // so that one click is enough

// Closing the panel must not throw away a half-written note. Kept in memory only, for each analyst.
const drafts = new Map<string, string>();

function Judge({ login, me, judged, expired }: {
  login: Incident;
  me: Reader;
  judged: () => void;
  expired: () => void;
}) {
  const blank = me.demo ? DEMO_NOTE : "";
  const draft = `${me.user} ${login.id}`;
  const [note, setNote] = useState(drafts.get(draft) ?? blank);
  const [problem, setProblem] = useState<string>();
  const [saved, setSaved] = useState<Verdict | "unlock">();
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);

  function write(text: string) {
    drafts.set(draft, text);
    setNote(text);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const action = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement).value as Verdict | "unlock";
    if (busy) return;
    setSaved(undefined);
    if (!note.trim()) {
      setProblem("Write a short note first. It is saved in the history.");
      field.current?.focus();
      return;
    }
    setBusy(true);
    try {
      if (action === "unlock") await api.unlock(login.user_id!, note, me.csrf_token);
      else await api.judge(login.id, action, note, me.csrf_token);
      setProblem(undefined);
      write(blank);
      setSaved(action);
      if (action === "unlock") field.current?.focus(); // its button disappears
      judged();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) expired();
      else if (error instanceof ApiError && error.status === 409) {
        setProblem("This account is not locked any more.");
        judged();
      } else setProblem(explain(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section>
        <h3>Your verdict</h3>
        {login.user === null ? (
          <p>This login belongs to no account, so there is nothing to judge.</p>
        ) : login.read_only ? (
          <p>
            {login.sample ? "Sample data is read-only." : "This earlier login is read-only."} You can judge the logins you make
            under Try a login.
          </p>
        ) : login.own ? (
          <p>This is your own login. Another analyst has to judge it.</p>
        ) : (
          <form id="judge" className="judge" onSubmit={send}>
            <p id="judge-help">
              Takeover signs {login.user} out everywhere, and this login no longer counts as usual. Real user makes it count
              again.
            </p>
            <label htmlFor="note">Note</label>
            <textarea
              id="note"
              ref={field}
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(event) => write(event.target.value)}
              aria-invalid={problem ? true : undefined}
              aria-describedby={problem ? "judge-problem" : "judge-help"}
            />
          </form>
        )}
        <h3>Verdict history</h3>
        {login.log.length === 0 ? (
          <p>No verdict yet.</p>
        ) : (
          <ol className="history">
            {login.log.map((entry, index) => (
              <li key={index}>
                <p>
                  {entry.action === "unlock" ? <span className="label">Unlocked</span> : <VerdictLabel verdict={entry.new_verdict!} />}{" "}
                  <span className="mono">{time(entry.at)}</span> by {by(entry.analyst, me)}
                </p>
                <p className="note">{entry.note}</p>
              </li>
            ))}
          </ol>
        )}
      </section>
      {!login.read_only && !login.own && login.user !== null && (
        <div className="decide">
          {problem && (
            <p id="judge-problem" className="problem" role="alert">
              {problem}
            </p>
          )}
          <p role="status" className="saved">
            {saved === "takeover" && `Saved as takeover. ${login.user} is signed out everywhere, and this login no longer counts as usual.`}
            {saved === "unlock" && `Unlocked. ${login.user} can log in again.`}
            {saved === "real_user" && "Saved as real user. This login counts as usual again if it was completed."}
          </p>
          <div className="buttons" role="group" aria-label="Your verdict">
            <button type="submit" form="judge" value="takeover" aria-describedby="judge-help">
              Takeover
            </button>
            <button type="submit" form="judge" value="real_user" aria-describedby="judge-help">
              Real user
            </button>
            {login.locked_until && (
              <button type="submit" form="judge" value="unlock">
                Unlock account
              </button>
            )}
          </div>
        </div>
      )}
    </>
  );
}
