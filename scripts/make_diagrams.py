"""Draw the pictures of README.md and docs/architecture.md, in the colours of the web app.

    .venv\\Scripts\\python.exe scripts\\make_diagrams.py

GitHub shows them as images: no scripts, no web fonts, and nothing from outside may load.
Phones get a narrow version, because the wide one is too small to read there.
"""

import re
import textwrap
from pathlib import Path

FOLDER = Path("docs/diagrams")
FONT = 'font-family="system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif"'
MONO = 'font-family="ui-monospace, Consolas, Menlo, monospace"'


def colours(css: str, theme: str) -> dict[str, str]:
    start = {"light": ":root {", "dark": ':root[data-theme="dark"] {'}[theme]
    return dict(re.findall(r"--([a-z-]+): (#[0-9a-f]{6});", css.split(start, 1)[1].split("}", 1)[0]))


def text(x: float, y: float, words: str, size: int = 14, extra: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" {extra}>{words}</text>'


def svg(width: int, height: int, title: str, style: str, body: list[str], c: dict[str, str]) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t" {FONT}>',
        f'<title id="t">{title}</title>', f"<style>{style}</style>",
        f'<rect width="{width}" height="{height}" rx="10" fill="{c["page"]}"/>', f'<g fill="{c["ink"]}">', *body,
        "</g>", "</svg>", ""])


def box(x: int, y: int, w: int, h: int, group: str, c: dict[str, str], name: str, *lines: str) -> str:
    rows = "".join(text(x + 14, y + 50 + 19 * at, line, 13, f'fill="{c["quiet"]}"') for at, line in enumerate(lines))
    return (f'<rect class="frame" x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{c["panel"]}" '
            f'stroke="{c["edge"]}"/><path d="M{x + 6} {y + 1}h{w - 12}" stroke="{c[group]}" stroke-width="3"/>'
            f'{text(x + 14, y + 29, name, 15, "font-weight=" + chr(34) + "600" + chr(34))}{rows}')


def arrow(x1: int, y1: int, x2: int, y2: int, colour: str) -> str:
    """Straight: across, down or up."""
    if y1 == y2:
        by = 6 if x2 > x1 else -6
        tip = f"M{x2 - by} {y2 - 5}L{x2} {y2}L{x2 - by} {y2 + 5}"
    else:
        by = 6 if y2 > y1 else -6
        tip = f"M{x2 - 5} {y2 - by}L{x2} {y2}L{x2 + 5} {y2 - by}"
    return f'<path d="M{x1} {y1}L{x2} {y2}{tip}" fill="none" stroke="{colour}" stroke-width="1.6"/>'


SYSTEM = ("The browser talks only to the API. The API uses Redis and Postgres. Migrations prepare Postgres at "
          "each start. All but the browser run in Docker on one computer.")


def architecture_phone(c: dict[str, str]) -> str:
    small = f'fill="{c["quiet"]}"'
    return svg(400, 584, SYSTEM, "", [
        f'<rect x="8" y="130" width="384" height="434" rx="12" fill="none" stroke="{c["edge"]}" stroke-dasharray="6 5"/>',
        f'<rect x="24" y="552" width="178" height="24" fill="{c["page"]}"/>', text(34, 569, "Docker, on one computer", 13),
        box(24, 20, 352, 84, "browser", c, "Browser", "React", "Shows the pages, decides nothing"),
        box(24, 154, 352, 84, "server", c, "API", "FastAPI", "Checks the password, adds up points, decides"),
        box(24, 284, 168, 122, "data", c, "Redis", "Sessions, waiting", "codes and counts of", "tries, in memory"),
        box(208, 284, 168, 122, "data", c, "Postgres", "Users, login attempts", "and the analyst log.", "Runs the seven rules"),
        box(24, 452, 352, 84, "server", c, "Migrations", "Create the tables and set the rights", "at each start, then stop"),
        arrow(200, 104, 200, 154, c["ink"]), text(210, 122, "HTTP", 12, small),
        arrow(108, 238, 108, 284, c["ink"]), text(118, 264, "password", 12, small),
        arrow(292, 238, 292, 284, c["ink"]), text(302, 264, "limited user", 12, small),
        arrow(292, 452, 292, 406, c["ink"]), text(302, 433, "table owner", 12, small),
    ], c)


def architecture(c: dict[str, str]) -> str:
    small = f'fill="{c["quiet"]}" text-anchor="middle"'
    body = [
        f'<rect x="222" y="20" width="560" height="360" rx="12" fill="none" stroke="{c["edge"]}" stroke-dasharray="6 5"/>',
        f'<rect x="238" y="368" width="178" height="24" fill="{c["page"]}"/>', text(248, 385, "Docker, on one computer", 13),
        box(18, 60, 150, 116, "browser", c, "Browser", "React", "Shows the pages,", "decides nothing"),
        box(258, 60, 190, 144, "server", c, "API", "FastAPI", "Checks the password,", "adds up points, decides"),
        box(548, 40, 214, 100, "data", c, "Redis", "Sessions, waiting codes and", "counts of tries, in memory"),
        box(548, 156, 214, 194, "data", c, "Postgres", "Users, login attempts", "and the analyst log.", "",
            "Runs the seven rules", "next to the login history"),
        box(258, 244, 190, 106, "server", c, "Migrations", "Create the tables and set", "the rights at each start,", "then stop"),
        arrow(168, 118, 258, 118, c["ink"]), text(195, 108, "HTTP", 12, small),
        arrow(448, 90, 548, 90, c["ink"]), text(498, 81, "password", 12, small),
        arrow(448, 188, 548, 188, c["ink"]), text(498, 179, "limited user", 12, small),
        arrow(448, 297, 548, 297, c["ink"]), text(498, 288, "table owner", 12, small),
    ]
    return svg(800, 404, SYSTEM, "", body, c)


# The New country example: when each step starts, and its sentence. The points are those of models/live/rules.json.
STEPS = [
    (0.0, "Someone logs in from Brazil with the right password."),
    (2.6, "The API checks that there were not too many tries."),
    (5.0, "The password is correct. Most websites would stop here."),
    (7.6, "But all 40 earlier logins of this user came from Norway."),
    (10.4, "Three of the seven rules fire, and their points add up."),
    (14.4, "The login gets 65 points. From 45 we ask for a code."),
    (17.2, "The right password alone was not enough."),
]
END, LENGTH = 21.4, 22.0   # the last 0.6 seconds fade back to the first frame
RULES = [("New country", 40), ("New internet provider", 15), ("New IP address", 10)]


# Where the seven boxes are (x, y, width, height), and the arrows between them.
WIDE = ([(20, 56, 160, 92), (220, 56, 160, 92), (420, 56, 160, 92), (620, 56, 160, 92), (500, 194, 280, 146),
         (260, 194, 200, 146), (20, 194, 200, 146)],
        [(180, 102, 220, 102), (380, 102, 420, 102), (580, 102, 620, 102), (700, 148, 700, 194), (500, 267, 460, 267),
         (260, 267, 220, 267)])
NARROW = ([(16, 56, 164, 92), (220, 56, 164, 92), (220, 188, 164, 92), (16, 188, 164, 92), (16, 320, 368, 146),
           (16, 506, 164, 146), (220, 506, 164, 146)],
          [(180, 102, 220, 102), (302, 148, 302, 188), (220, 234, 180, 234), (98, 280, 98, 320), (98, 466, 98, 506),
           (180, 579, 220, 579)])


def new_country(c: dict[str, str], phone: bool = False) -> str:
    """Without animation it shows the finished picture. The animation starts from nothing each time."""
    css: list[str] = []

    def part(seconds: float) -> str:
        return f"{100 * seconds / LENGTH:.2f}%"

    def appears(name: str, start: float, before: float = 0.0, until: float = END) -> str:
        """Faint or hidden until `start`, then there until `until`."""
        first = f"0%,{part(start)}{{opacity:{before}}}{part(start + 0.3)}," if start else f"0%{{opacity:{before}}}{part(0.3)},"
        css.append(f"@keyframes {name}{{{first}{part(until)}{{opacity:1}}{part(until + 0.3 if until < END else LENGTH)},"
                   f"100%{{opacity:{before}}}}}.{name}{{animation-name:{name}}}")
        return name

    def moves(name: str, start: float, x: int, y: int) -> str:
        css.append(f"@keyframes {name}{{0%,{part(start)}{{opacity:0;transform:none}}{part(start + 0.05)}{{opacity:1;transform:none}}"
                   f"{part(start + 1)}{{opacity:1;transform:translate({x}px,{y}px)}}"
                   f"{part(start + 1.2)},100%{{opacity:0;transform:translate({x}px,{y}px)}}}}.{name}{{animation-name:{name}}}")
        return name

    spots, ways = NARROW if phone else WIDE
    places = [   # colour group, name, lines
        ("browser", "Browser", "Right password,", "but in Brazil"),
        ("server", "API", "Our server"),
        ("server", "Password check", "Correct"),
        ("data", "Login history", "40 logins, all", "from Norway"),
        ("decision", "Seven rules"),
        ("decision", "Points"),
        ("decision", "Ask for a code", "Nobody is signed in", "until the right 6-digit", "code is entered"),
    ]
    body = [text(spots[0][0], 34, "A login from a new country", 17, 'font-weight="600"')]
    for at, (x1, y1, x2, y2) in enumerate(ways, 1):
        start = STEPS[at][0]
        body += [f'<g class="a {appears(f"w{at}", start, 0.25)}">{arrow(x1, y1, x2, y2, c["ink"])}</g>',
                 f'<circle class="a dot {moves(f"d{at}", start, x2 - x1, y2 - y1)}" cx="{x1}" cy="{y1}" r="6" fill="{c["violet-fill"]}"/>']
    for at, ((x, y, w, h), (group, name, *lines), (start, _)) in enumerate(zip(spots, places, STEPS, strict=True)):
        last = at == len(places) - 1
        label = f"{at + 1}. {name}"
        until = END if last else STEPS[at + 1][0]
        ring, soft = (c["careful"], c["careful-soft"]) if last else (c["violet-fill"], c["violet-soft"])
        body += [f'<g class="a {appears(f"b{at}", start, 0.35)}">{box(x, y, w, h, group, c, label, *lines)}</g>',
                 f'<g class="a {"" if last else "now "}{appears(f"n{at}", start, until=until)}">'
                 f'{box(x, y, w, h, group, c | {"panel": soft, "edge": ring}, label, *lines)}</g>']
        if name == "Seven rules":
            body.append(f'<g class="a {appears("rules", start, 0.35)}">')
            for row, (rule, points) in enumerate([*RULES, ("The other four rules", 0)]):
                on = appears(f"r{row}", start + 0.6 + 0.9 * row) if points else ""
                body += [text(x + 14, y + 60 + 24 * row, rule, 14, "" if points else f'fill="{c["quiet"]}"'),
                         text(x + w - 16, y + 60 + 24 * row, f"+{points}" if points else "0", 14,
                              f'class="a {on}" text-anchor="end" font-weight="600" {MONO}' if points
                              else f'text-anchor="end" fill="{c["quiet"]}" {MONO}')]
            body.append("</g>")
        if name == "Points":
            sums = [0, *(sum(points for _, points in RULES[:n]) for n in (1, 2, 3))]
            times = [STEPS[4][0] + 0.6 + 0.9 * n for n in range(3)]
            for n, value in enumerate(sums):
                shown = appears(f"s{n}", times[n - 1] if n else 0, until=times[n] if n < 3 else END)
                body.append(text(x + 14, y + 84, str(value), 44, f'class="a {"" if n == 3 else "now "}{shown}" font-weight="600" {MONO}'))
            body.append(text(x + 14, y + 124, "Code needed from 45", 13, f'fill="{c["quiet"]}"'))
    for at, (start, sentence) in enumerate(STEPS):
        until = END if at == len(STEPS) - 1 else STEPS[at + 1][0] - 0.3
        rows = textwrap.wrap(sentence, 36 if phone else 80)
        body.append(f'<g class="a {"" if at == 6 else "now "}{appears(f"t{at}", start, until=until)}" font-weight="600">'
                    + "".join(text(spots[0][0], (690 if phone else 380) + 25 * n, row, 18) for n, row in enumerate(rows)) + "</g>")
    style = (f".a{{animation:{LENGTH}s linear infinite}}.now,.dot{{opacity:0}}" + "".join(css)
             + "@media (prefers-reduced-motion:reduce){.a{animation:none}}")
    return svg(400 if phone else 800, 736 if phone else 400, "A login from Brazil has the right password, but all 40 earlier logins came from Norway. Three rules give "
                    "40, 15 and 10 points. Together 65, and from 45 KnownLogin asks for a code.", style, body, c)


def pictures() -> dict[str, str]:
    css = Path("web/src/styles.css").read_text(encoding="utf-8")
    return {f"{name}-{theme}.svg": draw(colours(css, theme)) for name, draw in
            (("architecture", architecture), ("architecture-phone", architecture_phone), ("new-country", new_country),
             ("new-country-phone", lambda c: new_country(c, phone=True))) for theme in ("light", "dark")}


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True)
    for name, picture in pictures().items():
        (FOLDER / name).write_text(picture, encoding="utf-8", newline="\n")
        print(name, len(picture), "bytes")
