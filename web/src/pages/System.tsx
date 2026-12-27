// "The system": compose.yaml as a picture. The boxes, connections and rights are those of that file and the migrations.
import { type Group, Icon, Legend, Lines, Mark } from "../diagram";
import { Controls, Speed, usePlayer } from "../player";

type Part = "browser" | "api" | "redis" | "db" | "migrate";

const PARTS: [part: Part, name: string, tool: string | undefined, group: Group, role: string, stores: string][] = [
  ["browser", "Browser", "React", "browser", "On the visitor's own device", "Light or dark mode, and cookies that scripts cannot read."],
  ["api", "API", "FastAPI", "server", "Checks, scores and decides", "Only a small log of requests that names nobody. Its own files are read-only."],
  ["redis", "Redis", "Redis", "data", "Things that expire", "Sessions, requests for a code and counts of tries. In memory only."],
  ["db", "Postgres", undefined, "data", "Things that stay longer", "Users, login attempts and the analyst log. Passwords as Argon2 hashes, authenticator secrets encrypted."],
  ["migrate", "Migrations", undefined, "server", "Run at each start, then stop", "Nothing. They create the tables and set the rights and limits."],
];
const ICON = { browser: "browser", api: "api", redis: "redis", db: "history", migrate: "migrate" } as const;

const CONNECTIONS: [from: string, to: string, leg: `${Part} ${Part}`, how: string, say: string][] = [
  ["Browser", "API", "browser api", "Port 8000, and only from this computer. The API accepts changes only from our own page.", "The browser sends every login to the API and talks to nothing else."],
  ["API", "Redis", "api redis", "With a password. Redis has no port outside Docker.", "The API keeps sessions and counts of tries in Redis, which forgets them after a while."],
  ["API", "Postgres", "api db", "As the user knownlogin_app, which has no right to delete rows, change tables or add real users. It can only call fixed functions that delete one account or old data. Postgres has no port outside Docker.", "The API reads and adds logins in Postgres. It can delete only through fixed functions with limits."],
  ["Migrations", "Postgres", "migrate db", "As the owner of the tables. Nothing else in the live system gets this password.", "At each start, the migrations prepare the tables and the limits in Postgres and then stop."],
];
const STEP_MS = 4000;
const LEGS = CONNECTIONS.map(([, , leg]) => leg);

const BOUNDARIES = [
  [
    "Between the browser and the API",
    "Anything a browser sends can be faked, so the API decides everything itself. Without the demo, the place comes from the connection. The device comes from what the browser says about itself, and a thief can copy that.",
  ],
  [
    "Between the API and the data",
    "Someone who broke into the API could read the data and add logins. They could not empty the tables, or edit or delete the verdict log. They could delete accounts one by one, but the database stops that after 10 in an hour, unless the owner chose another number.",
  ],
  [
    "Between users and analysts",
    "Only analysts see other people's logins, and an analyst always needs a code. In the demo, visitors see their own logins and the sample data.",
  ],
] as const;

export function System() {
  const player = usePlayer(CONNECTIONS.map(() => STEP_MS));
  const { step, ended, turn, pace, frozen, flow } = player;
  const current = CONNECTIONS[step - 1];
  const quiet = step === 0 || ended; // the whole picture, before and after
  const done = quiet ? LEGS : LEGS.slice(0, step - 1);
  const active = current?.[2].split(" ")[1]; // the box that the arrow reaches

  return (
    <>
      <div className="bar-row">
        <h2>What runs where</h2>
        <Speed player={player} />
      </div>
      <Controls
        player={player}
        say={
          current?.[4] ??
          (ended ? "Only the API can be reached from outside Docker." : "Five parts and four connections. Follow them one by one.")
        }
      />
      <div
        className="flow system"
        ref={flow}
        role="group"
        aria-label="The parts of the system"
        data-frozen={frozen || undefined}
        style={{ "--pace": pace } as React.CSSProperties}
      >
        <div className="boundary">
          <p className="tool">
            <Icon name="docker" /> Docker, on one computer
          </p>
        </div>
        {PARTS.map(([part, name, tool, group, role, stores]) => (
          <section
            key={part}
            className={part === active ? "box now" : "box"}
            data-place={part}
            data-group={group}
            data-state={part === active ? "now" : [...done, current?.[2]].join(" ").includes(part) ? "done" : "future"}
            aria-current={part === active ? "step" : undefined}
            style={{ gridArea: part }}
          >
            <Mark icon={ICON[part]} tool={tool === name ? undefined : tool} logo={tool} />
            <h3>{name}</h3>
            <small>{role}</small>
            <p className="fact">
              <b>Stores:</b> {stores}
            </p>
          </section>
        ))}
        <Lines legs={LEGS} now={current && { legs: [current[2]] }} done={done} turn={turn} numbered />
      </div>
      <Legend groups={["browser", "server", "data"]} />

      <section>
        <h2>Which connections are used</h2>
        <div className="panel">
          <table className="connections">
            <thead>
              <tr>
                <th scope="col">Connection</th>
                <th scope="col">How it is limited</th>
              </tr>
            </thead>
            <tbody>
              {CONNECTIONS.map(([from, to, leg, how], at) => (
                <tr key={leg}>
                  <th scope="row">
                    {at + 1}. {from} to {to}
                  </th>
                  <td>{how}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          The containers share one Docker network, so passwords keep them apart, not the network. Only the API can be reached
          from outside Docker.
        </p>
      </section>

      <section>
        <h2>Where trust ends</h2>
        <ul className="cards">
          {BOUNDARIES.map(([title, text]) => (
            <li key={title} className="panel">
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
