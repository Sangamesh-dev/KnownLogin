import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

type Theme = "light" | "dark";
const root = document.documentElement;
const opposite = (theme: Theme): Theme => (theme === "dark" ? "light" : "dark");

/** The file public/assets/theme-1.js has set the theme before the first paint. */
export function ThemeButton() {
  const [theme, setTheme] = useState<Theme>(root.dataset.theme === "dark" ? "dark" : "light");
  const button = useRef<HTMLButtonElement>(null);
  const wanted = useRef(theme); // the page changes a moment after the click, and the next click may come first

  function show() {
    root.classList.add("switching"); // no slow colour changes on single buttons and rows
    root.dataset.theme = wanted.current;
    flushSync(() => setTheme(wanted.current));
    void root.offsetHeight;
    root.classList.remove("switching");
  }

  // While the circle spreads, browsers send every click to the root element. Take the ones on this button.
  useEffect(() => {
    function take(event: MouseEvent) {
      const { left, right, top, bottom } = button.current!.getBoundingClientRect();
      const { clientX: x, clientY: y } = event;
      if (event.target !== root || x < left || x > right || y < top || y > bottom) return;
      if (event.type === "click") button.current!.click();
      else event.preventDefault(); // keeps the focus where it is
    }
    root.addEventListener("mousedown", take);
    root.addEventListener("click", take);
    return () => {
      root.removeEventListener("mousedown", take);
      root.removeEventListener("click", take);
    };
  }, []);

  function change() {
    wanted.current = opposite(wanted.current);
    try {
      localStorage.setItem("theme", wanted.current);
    } catch {
      // Storage is blocked: the choice lasts until the page is closed.
    }
    if (!("startViewTransition" in document) || matchMedia("(prefers-reduced-motion: reduce)").matches) return show();
    const { left, top, width, height } = button.current!.getBoundingClientRect();
    root.style.setProperty("--from-x", `${left + width / 2}px`);
    root.style.setProperty("--from-y", `${top + height / 2}px`);
    // It is refused when a newer click replaces it. The theme still changes.
    document.startViewTransition(show).ready.catch(() => undefined);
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
