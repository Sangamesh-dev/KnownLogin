// The parts that the diagrams share: tool logos, icons, colour groups and arrows.
import fastapi from "../../docs/brand/tools/fastapi.svg";
import reactDark from "../../docs/brand/tools/react-dark.svg";
import reactLight from "../../docs/brand/tools/react-light.svg";
import redis from "../../docs/brand/tools/redis.svg";
import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import type { Person, Place, Tone } from "./flow";

/** The colour of the top edge. Green, amber and red stay free for decisions. */
export const GROUPS = { browser: "Browser", server: "Server", data: "Data stores", decision: "Decision", person: "Person" };
export type Group = keyof typeof GROUPS;

export function Legend({ groups }: { groups: Group[] }) {
  return (
    <ul className="legend" aria-label="Colours">
      {groups.map((group) => (
        <li key={group} data-group={group}>
          {GROUPS[group]}
        </li>
      ))}
    </ul>
  );
}

// PostgreSQL and Docker do not allow their logos here, so they get our own icons. See docs/brand/credits.md.
const LOGOS: Partial<Record<string, ReactNode>> = {
  React: (
    <>
      <img className="on-light" src={reactLight} alt="" />
      <img className="on-dark" src={reactDark} alt="" />
    </>
  ),
  FastAPI: <img src={fastapi} alt="" />,
  Redis: <img src={redis} alt="" />,
};

/** What a box is built with. The name is always there too. */
export function Mark({ icon, tool, logo = tool }: { icon: IconName; tool?: string; logo?: string }) {
  return (
    <span className="tool">
      {(logo && LOGOS[logo]) ?? <Icon name={icon} />}
      {tool}
    </span>
  );
}

type Point = [x: number, y: number];
interface Rect {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export type Leg = `${string} ${string}`; // from one box to another, by their data-place

/** Where an arrow runs between two boxes, wherever the layout has put them. */
function corners(leg: Leg, a: Rect, b: Rect): Point[] {
  const middle = (one: Rect): Point => [(one.left + one.right) / 2, (one.top + one.bottom) / 2];
  if (leg === "code redis") {
    const [[ax, ay], [bx, by]] = [middle(a), middle(b)];
    if (a.left > b.right) {
      const under = Math.max(a.bottom, b.bottom) + 20;
      return [[ax, a.bottom], [ax, under], [bx, under], [bx, b.bottom]];
    }
    const beside = Math.max(a.right, b.right) + 12;
    return [[a.right, ay], [beside, ay], [beside, by], [b.right, by]];
  }
  const [left, right] = [Math.max(a.left, b.left), Math.min(a.right, b.right)];
  const [top, bottom] = [Math.max(a.top, b.top), Math.min(a.bottom, b.bottom)];
  if (top < bottom) {
    const y = (top + bottom) / 2;
    return a.right <= b.left ? [[a.right, y], [b.left, y]] : [[a.left, y], [b.right, y]];
  }
  if (left < right) {
    const x = (left + right) / 2;
    return a.bottom <= b.top ? [[x, a.bottom], [x, b.top]] : [[x, a.top], [x, b.bottom]];
  }
  if (a.left >= b.right) {
    const [between, from, to] = [(a.bottom + b.top) / 2, middle(a)[0], middle(b)[0]]; // on to the next row
    return [[from, a.bottom], [from, between], [to, between], [to, b.top]];
  }
  const [x, from, to] = [(a.right + b.left) / 2, a.top + (a.bottom - a.top) / 4, b.bottom - (b.bottom - b.top) / 4];
  return [[a.right, from], [x, from], [x, to], [b.left, to]];
}

const towards = ([x, y]: Point, [u, v]: Point, by: number): Point => [x + Math.sign(u - x) * by, y + Math.sign(v - y) * by];

/** The line with round corners, and its arrowhead. */
function draw(points: Point[]): [line: string, tip: string] {
  const line = points.map((point, at) => {
    const [before, after] = [points[at - 1], points[at + 1]];
    if (!before) return `M${point}`;
    return after ? `L${towards(point, before, 8)}Q${point} ${towards(point, after, 8)}` : `L${point}`;
  });
  const end = points.at(-1)!;
  const [x, y] = towards(end, points.at(-2)!, 6);
  const [dx, dy] = x === end[0] ? [5, 0] : [0, 5];
  return [line.join(""), `M${x - dx} ${y - dy}L${end}L${x + dx} ${y + dy}`];
}

interface LinesProps {
  legs: Leg[];
  now?: { legs: Leg[]; tone?: Tone };
  done: Leg[];
  turn?: number;
  numbered?: boolean; // 1, 2, 3 in the middle of the arrows
}

/** The arrows. The ones of the current step move, the finished ones stay solid. */
export function Lines({ legs, now, done, turn = 0, numbered }: LinesProps) {
  const lines = useRef<SVGSVGElement>(null);
  const [boxes, setBoxes] = useState<Partial<Record<string, Rect>>>({});
  useLayoutEffect(() => {
    const flow = lines.current!.parentElement!;
    const all = [...flow.querySelectorAll<HTMLElement>(".box")];
    const measure = () =>
      setBoxes(
        Object.fromEntries(
          all.map((one) => [
            one.dataset.place!,
            {
              left: one.offsetLeft,
              top: one.offsetTop,
              right: one.offsetLeft + one.offsetWidth,
              bottom: one.offsetTop + one.offsetHeight,
            },
          ]),
        ),
      );
    measure();
    const watch = new ResizeObserver(measure);
    [flow, ...all].forEach((one) => watch.observe(one));
    return () => watch.disconnect();
  }, []);

  const drawn = legs.flatMap((leg) => {
    const [a, b] = leg.split(" ").map((place) => boxes[place]);
    if (!a || !b) return [];
    const points = corners(leg, a, b);
    const [[x, y], [u, v]] = [points[0]!, points.at(-1)!];
    const order = now?.legs.indexOf(leg) ?? -1;
    return [{ leg, order, paths: draw(points), middle: { left: (x + u) / 2, top: (y + v) / 2 } }];
  });
  return (
    <>
      <svg className="lines" ref={lines} aria-hidden="true">
        {drawn.map(({ leg, order, paths: [line, tip] }) => (
          <g
            key={order < 0 ? leg : `${leg} ${turn}`}
            className={order < 0 ? undefined : "now"}
            data-state={order < 0 ? (done.includes(leg) ? "done" : "future") : "now"}
            data-tone={order < 0 ? undefined : now?.tone}
          >
            <path className="line" data-leg={leg} d={line} />
            <path d={tip} />
          </g>
        ))}
      </svg>
      {drawn
        .filter(({ order }) => order >= 0)
        .map(({ leg, order, paths: [line] }) => (
          <span key={`${leg} ${turn}`} className="way now" aria-hidden="true">
            <span
              className="dot"
              data-tone={now?.tone}
              style={{ offsetPath: `path("${line}")`, "--order": order } as React.CSSProperties}
            />
          </span>
        ))}
      {numbered &&
        drawn.map(({ leg, order, middle }, at) => (
          <span key={leg} className="number on-line" data-state={order < 0 ? undefined : "now"} style={middle} aria-hidden="true">
            {at + 1}
          </span>
        ))}
    </>
  );
}

type IconName = Place | Person["who"] | "migrate" | "docker";

// Our own icons, all in one stroke.
const ICONS: Record<IconName, ReactNode> = {
  browser: <path d="M3 5h18v14H3zM3 9.5h18M6 7.25h.01M8.5 7.25h.01" />,
  api: <path d="M4 4h16v6.5H4zM4 13.5h16V20H4zM7.5 7.25h.01M7.5 16.75h.01M11 7.25h5.5M11 16.75h5.5" />,
  redis: <path d="M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l2.5 2M9.5 2.5h5" />,
  password: <path d="M8 19a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM11.2 11.3 20 2.5M16 6.5l3 3M8 14.5h.01" />,
  history: <path d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />,
  rules: <path d="m3.5 6 1.5 1.5L8 4.5M3.5 13 5 14.5l3-3M3.5 20 5 21.5l3-3M11.5 6H21M11.5 13H21M11.5 20H21" />,
  points: <path d="M4 18a9 9 0 1 1 16 0M12 14l4-5M12 14h.01M4 18h2.5M17.5 18H20" />,
  allow: <path d="M13 3h7v18h-7M3 12h11M10.5 8l4 4-4 4" />,
  code: <path d="M7 2.5h10v19H7zM10 8.5h.01M14 8.5h.01M10 12h.01M14 12h.01M10 15.5h.01M14 15.5h.01" />,
  analyst: <path d="M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15zM16 16l5 5M7.5 10.5l2 2 4-4" />,
  migrate: <path d="M4 4h10v6H4zM10 14h10v6H10zM7 10v7h3M7 17h3M17 14V7h-3" />,
  docker: <path d="M12 2.5 20.5 7v10L12 21.5 3.5 17V7zM3.5 7 12 11.5 20.5 7M12 11.5v10" />,
  Someone: <path d="M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM3.5 21c.6-4 3.9-6 8.5-6s7.9 2 8.5 6" strokeDasharray="2.6 2.4" />,
  "Real user": <path d="M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM3.5 21c.6-4 3.9-6 8.5-6s7.9 2 8.5 6" />,
  Thief: (
    <>
      <path d="M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM3.5 21c.6-4 3.9-6 8.5-6s7.9 2 8.5 6" />
      <path d="M7 5.8h10v2.9H7z" fill="currentColor" stroke="none" />
    </>
  ),
};

export const Icon = ({ name }: { name: IconName }) => (
  <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
    {ICONS[name]}
  </svg>
);
