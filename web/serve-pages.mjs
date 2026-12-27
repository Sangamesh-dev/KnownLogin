// Serves the finished browser demo the way GitHub Pages does, to test it and to look at it:
// http://localhost:8080/KnownLogin/
import { readFile, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize, sep } from "node:path";

const FOLDER = join(import.meta.dirname, "dist-pages");
const BASE = "/KnownLogin/";
const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2",
};
const isFile = async (path) => (await stat(path).catch(() => undefined))?.isFile() ?? false;

createServer(async (request, response) => {
  const send = async (status, path) => {
    response.writeHead(status, { "Content-Type": TYPES[extname(path)] ?? "application/octet-stream", "Cache-Control": "no-cache" });
    response.end(await readFile(path));
  };
  try {
    const address = decodeURIComponent(new URL(request.url, "http://localhost").pathname);
    if (address === BASE.slice(0, -1)) return response.writeHead(301, { Location: BASE }).end();
    const path = normalize(join(FOLDER, address.slice(BASE.length)));
    if (address.startsWith(BASE) && (path + sep).startsWith(FOLDER + sep))
      for (const file of [path, `${path}.html`, join(path, "index.html")]) if (await isFile(file)) return await send(200, file);
    await send(404, join(FOLDER, "404.html"));
  } catch {
    response.writeHead(400).end();
  }
}).listen(8080);
