import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

type Theme = "light" | "dark";
const root = document.documentElement;
// The browser demo shares its address with other pages of the same owner. vite.config.ts changes theme-1.js the same way.
const SAVED_AS = import.meta.env.MODE === "pages" ? "knownlogin-theme" : "theme";
const CONTROLS = "a, button, input, label, select, summary, textarea";
const opposite = (theme: Theme): Theme => (theme === "dark" ? "light" : "dark");

/** The file public/assets/theme-1.js has set the theme before the first paint. */
export function ThemeButton() {
  const [theme, setTheme] = useState<Theme>(root.dataset.theme === "dark" ? "dark" : "light");
  const button = useRef<HTMLButtonElement>(null);
  const spread = useRef<ViewTransition>(undefined);
  const wanted = useRef(theme); // the page changes a moment after the click, and the next click may come first

  function show() {
    root.classList.add("switching"); // no slow colour changes on single buttons and rows
    root.dataset.theme = wanted.current;
    flushSync(() => setTheme(wanted.current));
    void root.offsetHeight;
    root.classList.remove("switching");
  }

  // While the circle spreads, Chrome sends every click to the root element. End the movement, and pass the click on to
  // what is under it. For Firefox, one line in styles.css is enough.
  useEffect(() => {
    let start: MouseEvent | undefined;
    const under = ({ clientX, clientY }: MouseEvent) =>
      document.elementFromPoint(clientX, clientY)?.closest<HTMLElement>(CONTROLS);
    function press(event: MouseEvent) {
      start = event.target === root && !event.button ? event : undefined;
      if (start) event.preventDefault(); // keeps the focus until the click
    }
    function click(event: MouseEvent) {
      if (event.target !== root || !start) return;
      spread.current?.skipTransition();
      const control = under(event);
      if (!control || control !== under(start)) return; // pressed and released in different places
      control.focus();
      control.dispatchEvent(new MouseEvent("click", event)); // with Ctrl or Shift, if they were held
      if (control instanceof HTMLSelectElement) control.showPicker?.();
    }
    root.addEventListener("mousedown", press);
    root.addEventListener("click", click);
    return () => {
      root.removeEventListener("mousedown", press);
      root.removeEventListener("click", click);
    };
  }, []);

  function change() {
    wanted.current = opposite(wanted.current);
    try {
      localStorage.setItem(SAVED_AS, wanted.current);
    } catch {
      // Storage is blocked: the choice lasts until the page is closed.
    }
    if (!("startViewTransition" in document) || matchMedia("(prefers-reduced-motion: reduce)").matches) return show();
    const { left, top, width, height } = button.current!.getBoundingClientRect();
    root.style.setProperty("--from-x", `${left + width / 2}px`);
    root.style.setProperty("--from-y", `${top + height / 2}px`);
    // It is refused when a newer click replaces it. The theme still changes.
    spread.current = document.startViewTransition(show);
    spread.current.ready.catch(() => undefined);
  }

  return (
    <button ref={button} type="button" className="theme" aria-label={`Switch to ${opposite(theme)} mode`} onClick={change}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <clipPath id="crescent">
          {/* Everything except a round bite, which waits outside the sun. */}
          <path className="bite" clipRule="evenodd" d="M-24-24h72v72h-72zM18 5a7 7 0 1 0 14 0a7 7 0 1 0-14 0z" />
        </clipPath>
        <g clipPath="url(#crescent)">
          <circle className="disc" cx="12" cy="12" r="4.5" />
        </g>
        <path className="rays" d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3M4.6 4.6l2.1 2.1M17.3 17.3l2.1 2.1M4.6 19.4l2.1-2.1M17.3 6.7l2.1-2.1" />
      </svg>
    </button>
  );
}
