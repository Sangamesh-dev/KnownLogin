import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const SITE = "https://sangamesh.is-a.dev";
const BASE = "/KnownLogin/"; // GitHub Pages serves the repository under its name, with these capital letters
const PAGES = ["how-it-works", "how-it-works/system", "how-it-works/rules", "logins", "results", "privacy"];

/** Files that the browser demo has its own version of. The normal build never reads the ones on the right. */
const OWN_VERSION: Record<string, string> = {
  "src/server.ts": "src/demo/server.ts",
  "src/edition.ts": "src/demo/edition.tsx",
  "src/pages/Privacy.tsx": "src/demo/Privacy.tsx",
  "src/pages/LogIn.tsx": "src/demo/leftOut.ts",
  "src/pages/Account.tsx": "src/demo/leftOut.ts",
};

// GitHub Pages sends no headers of ours, so the policy is in the page. It cannot say who may put the page in a frame.
const POLICY =
  "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'none'; " +
  "base-uri 'none'; form-action 'none'; require-trusted-types-for 'script'; trusted-types 'none'";
const TITLE = "KnownLogin: a stolen password shouldn't be enough";
const DESCRIPTION =
  "KnownLogin asks for a code when a login looks unusual. Try five logins in your browser, with invented people and the real rules.";
const PREVIEW = "../docs/brand/social-preview.png";

function replaceOnce(text: string, old: string, by: string) {
  if (text.split(old).length !== 2) throw new Error(`Expected once: ${old}`);
  return text.replace(old, () => by);
}

/** Turns the app into the browser demo: static files for GitHub Pages, without a server. */
function browserDemo(): Plugin {
  const root = import.meta.dirname;
  const meta = (attrs: Record<string, string>) => ({ tag: "meta", attrs, injectTo: "head-prepend" as const });
  return {
    name: "browser-demo",
    enforce: "pre",
    async resolveId(source, importer) {
      const found = await this.resolve(source, importer, { skipSelf: true });
      const own = found && OWN_VERSION[relative(root, found.id).replaceAll("\\", "/")];
      return own ? resolve(root, own) : null;
    },
    transformIndexHtml(html, { bundle }) {
      const font = Object.keys(bundle!).find((name) => name.startsWith("assets/geist-latin-wght-normal"));
      const page = replaceOnce(html, "<title>KnownLogin</title>", `<title>${TITLE}</title>`);
      return {
        html: replaceOnce(page, '<meta charset="utf-8" />', "").replace(/(<meta name="description" content=")[^"]*/, `$1${DESCRIPTION}`),
        tags: [
          meta({ charset: "utf-8" }), // before the policy, which has to come before every file
          meta({ "http-equiv": "Content-Security-Policy", content: POLICY }),
          meta({ name: "referrer", content: "no-referrer" }),
          meta({ property: "og:type", content: "website" }),
          meta({ property: "og:site_name", content: "KnownLogin" }),
          meta({ property: "og:title", content: TITLE }),
          meta({ property: "og:description", content: DESCRIPTION }),
          meta({ property: "og:url", content: SITE + BASE }),
          meta({ property: "og:image", content: `${SITE}${BASE}social-preview.png` }),
          meta({ property: "og:image:width", content: "1280" }),
          meta({ property: "og:image:height", content: "640" }),
          meta({ property: "og:image:alt", content: "The KnownLogin logo beside a login from Brazil that needs a code." }),
          meta({ name: "twitter:card", content: "summary_large_image" }),
          // Asked for early, so that the text does not move when it arrives.
          { tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: true, href: `${BASE}${font}` } },
        ],
      };
    },
    writeBundle({ dir }) {
      const file = (name: string) => resolve(dir!, name);
      const theme = file("assets/theme-1.js");
      writeFileSync(theme, replaceOnce(readFileSync(theme, "utf8"), 'getItem("theme")', 'getItem("knownlogin-theme")'));
      copyFileSync(resolve(root, PREVIEW), file("social-preview.png"));
      // Every page is a file, so that it opens directly. With and without a slash at the end.
      for (const name of [...PAGES.flatMap((page) => [`${page}.html`, `${page}/index.html`]), "404.html"]) {
        mkdirSync(dirname(file(name)), { recursive: true });
        copyFileSync(file("index.html"), file(name));
      }
    },
  };
}

export default defineConfig(({ mode }) => ({
  base: mode === "pages" ? BASE : "/",
  plugins: [react(), mode === "pages" && browserDemo()],
  build: {
    outDir: mode === "pages" ? "dist-pages" : "dist",
    assetsInlineLimit: 0, // the security policy refuses data: addresses
    modulePreload: { polyfill: false },
  },
}));
