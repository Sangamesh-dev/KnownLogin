import { type RefObject, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, explain, type Incident, type LoginRow, type Reader } from "../api";
import { DecisionLabel, Message, VerdictLabel } from "../parts";
import { go, Link } from "../router";
import { country, device, RULES, STATUS, time } from "../words";
import { Investigation } from "./Investigation";

const EVERY_SECONDS = 5;
const PAGE = 25;

type Filters = Record<string, string>;

interface Props {
  me: Reader;
  open?: number;
  heading: RefObject<HTMLHeadingElement | null>;
  expired: () => void;
}

export function Logins({ me, open, heading, expired }: Props) {
  const [filters, setFilters] = useState<Filters>({});
  const [pages, setPages] = useState<number[]>([]); // where each older page starts
  const [rows, setRows] = useState<LoginRow[]>();
  const [older, setOlder] = useState<number | null>(null);
  const [waiting, setWaiting] = useState(0); // new logins the reader has not asked for yet
  const [fresh, setFresh] = useState<ReadonlySet<number>>(new Set());
  const [paused, setPaused] = useState(false);
  const [problem, setProblem] = useState<string>();
  const newest = useRef<ReadonlySet<number>>(undefined); // the first page, as the reader last saw it
  const asked = useRef(0);

  const fail = useCallback((error: unknown) => {
    if (error instanceof ApiError && error.status === 401) expired();
    else setProblem(explain(error));
  }, [expired]);

  const ask = useCallback(
    (before?: number) =>
      api.logins({
        limit: String(PAGE),
        ...(filters.starting ? {} : { starting: "false" }),
        ...Object.fromEntries(Object.entries(filters).filter(([name, value]) => value && name !== "starting")),
        ...(before ? { before: String(before) } : {}),
      }),
    [filters],
  );

  const before = pages.at(-1);
  const load = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const page = await ask(before);
      if (mine !== asked.current) return; // the filters changed while we waited
      if (!before) {
        const seen = newest.current;
        setFresh(new Set(seen ? page.logins.map((row) => row.id).filter((id) => !seen.has(id)) : []));
        newest.current = new Set(page.logins.map((row) => row.id));
        setWaiting(0);
      }
      setRows(page.logins);
      setOlder(page.next_before);
      setProblem(undefined);
    } catch (error) {
      fail(error);
    }
  }, [ask, before, fail]);
  useEffect(() => void load(), [load]);

  /** The panel just asked for this login, so its row must say the same, also while the list is paused. */
  const update = useCallback(({ id, decision, outcome, verdict }: Incident) => {
    setRows((shown) => shown?.map((row) => (row.id === id ? { ...row, decision, outcome, verdict } : row)));
  }, []);

  // Look for news without moving anything: known rows are updated in place, new ones are only counted.
  useEffect(() => {
    if (paused) return;
    let gone = false;
    const timer = window.setInterval(async () => {
      if (document.hidden) return;
      try {
        const first = await ask();
        if (gone) return;
        const now = new Map(first.logins.map((row) => [row.id, row]));
        setRows((shown) => shown?.map((row) => now.get(row.id) ?? row));
        const seen = newest.current;
        setWaiting(seen ? first.logins.filter((row) => !seen.has(row.id)).length : 0);
        setProblem(undefined);
      } catch (error) {
        if (!gone) fail(error);
      }
    }, EVERY_SECONDS * 1000);
    return () => {
      gone = true;
      window.clearInterval(timer);
    };
  }, [paused, ask, fail]);

  // When the panel closes, by Esc, the button or Back, return to the row it came from.
  const lastOpen = useRef(open);
  useEffect(() => {
    if (open) lastOpen.current = open;
    else if (lastOpen.current && rows) {
      (document.getElementById(`login-${lastOpen.current}`) ?? heading.current)?.focus();
      lastOpen.current = undefined;
    }
  }, [open, rows, heading]);

  const filterBy = (wanted: Filters) => {
    newest.current = undefined;
    setPages([]);
    setFilters(wanted);
  };
  /** For buttons that disappear or change the whole list: go on from the top, not from nowhere. */
  const fromTop = (action: () => void) => () => {
    action();
    heading.current?.focus();
  };
  const filtered = Object.values(filters).some(Boolean);

  return (
    <>
      <div className="list">
        <div className="bar-row">
          <p>
            {me.demo ? "Your own logins and some sample data." : "The logins of all users."} {paused ? "Paused." : `Checked every ${EVERY_SECONDS} seconds.`}
          </p>
          <button type="button" aria-pressed={paused} onClick={() => setPaused(!paused)}>
            Pause
          </button>
        </div>
        <FilterForm filters={filters} change={(name, value) => filterBy({ ...filters, [name]: value })} startingLogins={me.demo?.earlier_logins} />
        {problem && <Message action={<button type="button" onClick={fromTop(load)}>Try again</button>}>{problem}</Message>}
        <div className="news" role="status">
          {waiting > 0 && (
            <button
              type="button"
              onClick={fromTop(() => {
                if (before) setPages([]);
                else void load();
              })}
            >
              Show {waiting === PAGE ? `${PAGE} or more` : waiting} new {waiting === 1 ? "login" : "logins"}
            </button>
          )}
        </div>
        {!rows && !problem && <p role="status">Loading</p>}
        {rows && !rows.length && (
          <p>
            {filtered ? "No login matches these filters. " : "No logins yet. "}
            {filtered ? (
              <button type="button" onClick={fromTop(() => filterBy({}))}>
                Clear filters
              </button>
            ) : (
              me.demo && <Link href="/">Try a login</Link>
            )}
          </p>
        )}
        {rows && rows.length > 0 && (
          <table className="logins">
            <caption className="hidden">Logins, the newest first</caption>
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">User</th>
                <th scope="col">Country</th>
                <th scope="col">Device</th>
                <th scope="col">Points</th>
                <th scope="col">Decision</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className={[row.id === open && "open", fresh.has(row.id) && "fresh"].filter(Boolean).join(" ")}>
                  <td>
                    <Link
                      id={`login-${row.id}`}
                      className="mono"
                      href={`/logins/${row.id}`}
                      aria-current={row.id === open ? "true" : undefined}
                    >
                      <span className="hidden">Open the login at </span>
                      {time(row.at)}
                    </Link>
                  </td>
                  <td>
                    <span className="name">{row.user ?? "No such user"}</span>
                    {row.sample && <small>Sample data</small>}
                  </td>
                  <td>{country(row.country)}</td>
                  <td>{device(row)}</td>
                  <td>
                    {row.score === null ? (
                      <span className="none">Not scored</span>
                    ) : (
                      <>
                        <span className="mono">{row.score}</span>
                        <span className="phone"> points</span>
                      </>
                    )}
                  </td>
                  <td>
                    <DecisionLabel decision={row.decision} />
                  </td>
                  <td>
                    {STATUS[row.outcome]} {row.verdict && <VerdictLabel verdict={row.verdict} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {rows && (pages.length > 0 || older) && (
          <nav className="pages" aria-label="Pages of logins">
            <button type="button" disabled={!pages.length} onClick={fromTop(() => setPages(pages.slice(0, -1)))}>
              Newer
            </button>
            <span>Page {pages.length + 1}</span>
            <button type="button" disabled={!older} onClick={fromTop(() => older && setPages([...pages, older]))}>
              Older
            </button>
          </nav>
        )}
      </div>
      {open !== undefined && (
        <Investigation
          id={open}
          row={rows?.find((row) => row.id === open)}
          me={me}
          close={() => go("/logins")}
          loaded={update}
          changed={load}
          expired={expired}
        />
      )}
    </>
  );
}

const CHOICES: [name: string, label: string, options: [string, string][]][] = [
  ["decision", "Decision", [["allow", "Allowed"], ["challenge", "Code needed"], ["block", "Blocked"], ["reject", "Refused"]]],
  ["outcome", "Status", Object.entries(STATUS)],
  ["reason", "Rule that fired", Object.entries(RULES)],
  ["verdict", "Verdict", [["takeover", "Takeover"], ["real_user", "Real user"], ["none", "None yet"]]],
];

function FilterForm({ filters, change, startingLogins }: {
  filters: Filters;
  change: (name: string, value: string) => void;
  startingLogins?: number; // only a demo user has invented ones
}) {
  const select = ([name, label, options]: (typeof CHOICES)[number]) => (
    <label key={name}>
      {label}
      <select value={filters[name] ?? ""} onChange={(event) => change(name, event.target.value)}>
        <option value="">Any</option>
        {options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </label>
  );
  const day = (name: string, label: string) => (
    <label>
      {label}
      <input
        type="datetime-local"
        onChange={(event) => change(name, event.target.value && new Date(event.target.value).toISOString())}
      />
    </label>
  );
  return (
    <form className="filters" aria-label="Filters" onSubmit={(event) => event.preventDefault()}>
      <div>{CHOICES.slice(0, 3).map(select)}</div>
      <details>
        <summary>More filters</summary>
        <div>
          {CHOICES.slice(3).map(select)}
          <label>
            User name
            <input type="text" maxLength={100} value={filters.user ?? ""} onChange={(event) => change("user", event.target.value)} />
          </label>
          <label>
            Points, at least
            <input
              type="number"
              min={0}
              max={1000}
              value={filters.min_score ?? ""}
              onChange={(event) => change("min_score", event.target.validity.valid ? event.target.value : "")}
            />
          </label>
          {day("since", "From")}
          {day("until", "Until")}
          <label className="check">
            <input
              type="checkbox"
              checked={Boolean(filters.no_history)}
              onChange={(event) => change("no_history", event.target.checked ? "true" : "")}
            />
            Only first-ever logins
          </label>
          {startingLogins && (
            <label className="check">
              <input
                type="checkbox"
                checked={Boolean(filters.starting)}
                onChange={(event) => change("starting", event.target.checked ? "true" : "")}
              />
              Show the {startingLogins} earlier logins
            </label>
          )}
        </div>
      </details>
    </form>
  );
}
