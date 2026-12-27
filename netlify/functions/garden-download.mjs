/**
 * Netlify Function: the free book The Self-Running Garden (/garden/, an unlisted page). No session, token or license.
 * The files live in the private `garden-files` Blobs store, not in site/, so the repo does not carry a 25 MB PDF.
 *
 *   GET|HEAD /garden/files/the-self-running-garden.pdf -> the book
 *   GET|HEAD /garden/files/the-self-running-garden.epub -> the same book as an EPUB
 *   GET|HEAD /garden/files/garden-brain.yaml           -> the controller program printed in Chapter 9
 *
 * netlify.toml rewrites /garden/files/* here (status 200, force; ?file=<name>). Only those three names are served.
 * Responses stream from Blobs, past the 6 MB buffered-response limit. Cached for five minutes, so a corrected PDF
 * reaches readers quickly.
 *
 * Downloads are counted in `garden-stats` as plain integers: downloads:<file> and day:<date>. No IP address, no
 * User-Agent, nothing personal. Crawlers and HEAD requests are not counted, and a failed count never blocks a download.
 */
import { getStore } from "@netlify/blobs";

const FILE_STORE = "garden-files";
const STATS_STORE = "garden-stats";
const TYPES = {
  "the-self-running-garden.pdf": "application/pdf",
  "the-self-running-garden.epub": "application/epub+zip",
  "garden-brain.yaml": "application/yaml; charset=utf-8",
};
const PREFIX = "/garden/files/";
// Not a person downloading: crawlers, link checkers, headless browsers and HTTP libraries (same list as wallpaper-download).
const BOT_UA = new RegExp(
  "bot|crawl|spider|slurp|preview|facebookexternalhit|headless|linkcheck|" +
    "curl|wget|python-requests|python-urllib|python-httpx|aiohttp|httpclient|node-fetch|undici|axios|" +
    "go-http-client|okhttp|java/|libwww-perl|scrapy|^node$",
  "i",
);

function notFound() {
  return new Response("Not found", {
    status: 404,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "public, max-age=60" },
  });
}

async function bump(stats, key) {
  const n = parseInt((await stats.get(key)) || "0", 10) || 0;
  await stats.set(key, String(n + 1));
}

async function countDownload(request, name) {
  try {
    const ua = request.headers.get("user-agent") || "";
    if (!ua || BOT_UA.test(ua)) return;
    const stats = getStore(STATS_STORE);
    await bump(stats, `downloads:${name}`);
    await bump(stats, `day:${new Date().toISOString().slice(0, 10)}`);
  } catch {
    // Counting is best effort.
  }
}

/** The file name the request is for (?file= or the path), or null. */
function requestedName(url) {
  let name = url.searchParams.get("file");
  if (name === null) {
    let path;
    try {
      path = decodeURIComponent(url.pathname);
    } catch {
      return null;
    }
    if (!path.startsWith(PREFIX)) return null;
    name = path.slice(PREFIX.length);
  }
  if (Object.hasOwn(TYPES, name)) return name;
  return null;
}

export default async function handler(request) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  const name = requestedName(new URL(request.url));
  if (!name) return notFound();

  let found;
  try {
    found = await getStore(FILE_STORE).getWithMetadata(name, { type: "stream" });
  } catch {
    return new Response("Temporarily unavailable", { status: 503, headers: { "Cache-Control": "no-store" } });
  }
  if (!found) return notFound();

  const headers = {
    "Content-Type": TYPES[name],
    "Cache-Control": "public, max-age=300",
    "Content-Disposition": `attachment; filename="${name}"`,
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
  };
  const size = found.metadata && found.metadata.size;
  if (size) headers["Content-Length"] = String(size);

  if (request.method === "HEAD") return new Response(null, { status: 200, headers });
  await countDownload(request, name);
  return new Response(found.data, { status: 200, headers });
}
