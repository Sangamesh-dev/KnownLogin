// Three pages and one panel do not need a routing library.
import { type AnchorHTMLAttributes, type MouseEvent, useSyncExternalStore } from "react";

const CHANGED = "knownlogin:address";
const BASE = import.meta.env.BASE_URL.slice(0, -1); // empty, or "/KnownLogin" in the browser demo

/** The address within the app. GitHub Pages may add a slash at the end. */
const here = () => (BASE ? window.location.pathname.slice(BASE.length).replace(/\/$/, "") || "/" : window.location.pathname);

function subscribe(changed: () => void) {
  window.addEventListener("popstate", changed);
  window.addEventListener(CHANGED, changed);
  return () => {
    window.removeEventListener("popstate", changed);
    window.removeEventListener(CHANGED, changed);
  };
}

export const useAddress = () => useSyncExternalStore(subscribe, here);

export function go(address: string) {
  if (address !== here()) window.history.pushState(null, "", BASE + address);
  window.dispatchEvent(new Event(CHANGED));
}

export function Link({ href, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  function follow(event: MouseEvent) {
    // New tab, new window and download stay with the browser.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(href);
  }
  return <a href={BASE + href} onClick={follow} {...rest} />;
}
