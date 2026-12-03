/**
 * Netlify Function — arXiv metadata proxy for the citation generator.
 *
 * GET /.netlify/functions/arxiv-lookup?id=<arxiv-id>
 *
 * export.arxiv.org's query API sends no Access-Control-Allow-Origin header
 * (confirmed 2026-09-21), so it can never be called directly from a browser
 * no matter what CSP allows — unlike Crossref and Open Library, which do
 * support cross-origin fetches and are called directly from the client. This
 * function fetches arXiv server-side (no CORS restriction there) and returns
 * the same Atom XML unchanged, so the client's existing DOMParser-based
 * parsing in citation-generator/index.html needs no change beyond the URL.
 */

const ARXIV_API = "https://export.arxiv.org/api/query";

// New-style (1706.03762, optionally versioned 1706.03762v2) or old-style
// (hep-th/9901001) arXiv identifiers. Rejects anything else so this can't be
// used as an open relay to arbitrary query strings against arXiv's API.
const ARXIV_ID_RE = /^([a-z-]+(\.[A-Z]{2})?\/\d{7}|\d{4}\.\d{4,5})(v\d+)?$/i;

function jsonResponse(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

// arXiv answers bursts with 503 (and sometimes 429) plus a Retry-After of a second or two, and a slow
// export.arxiv.org used to hang this function until Netlify killed it. One request gets at most
// FETCH_TIMEOUT_MS; a 503/429 is retried once when arXiv asks for a wait of at most RETRY_AFTER_CAP_MS and
// the whole lookup still fits in BUDGET_MS (Netlify's synchronous limit is 10 s). Anything else that
// means "arXiv is busy" (a second 503/429, a longer Retry-After, a timeout) returns 503 arxiv_unavailable,
// which the citation generator shows as "arXiv is busy, try again in a minute".
export const BUDGET_MS = 9000;
export const FETCH_TIMEOUT_MS = 8000;
export const RETRY_AFTER_CAP_MS = 2000;
const DEFAULT_RETRY_MS = 1000;
const MIN_ATTEMPT_MS = 2000; // don't start a retry with less time than this left

// Swappable in tests so they don't sleep for real.
export const timing = {
  now: () => Date.now(),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
};

function retryAfterMs(resp) {
  const raw = resp.headers.get("retry-after");
  if (raw == null || raw === "") return DEFAULT_RETRY_MS;
  const secs = Number(raw);
  if (Number.isFinite(secs) && secs >= 0) return secs * 1000;
  const at = Date.parse(raw);
  return Number.isFinite(at) ? Math.max(0, at - Date.now()) : DEFAULT_RETRY_MS;
}

function unavailable(reason) {
  console.warn("arxiv-lookup: arXiv unavailable:", reason);
  return jsonResponse(503, {
    error: "arxiv_unavailable",
    detail: "arXiv is busy, try again in a minute.",
  });
}

export default async function handler(request) {
  if (request.method !== "GET") {
    return jsonResponse(405, { error: "method_not_allowed" });
  }

  const id = new URL(request.url).searchParams.get("id") || "";
  if (!ARXIV_ID_RE.test(id)) {
    return jsonResponse(400, { error: "invalid_arxiv_id" });
  }

  const url = `${ARXIV_API}?id_list=${encodeURIComponent(id)}&max_results=1`;
  const deadline = timing.now() + BUDGET_MS;
  let resp;
  for (let attempt = 0; ; attempt++) {
    const left = deadline - timing.now();
    try {
      resp = await fetch(url, { signal: AbortSignal.timeout(Math.min(FETCH_TIMEOUT_MS, left)) });
    } catch (err) {
      if (err?.name === "TimeoutError" || err?.name === "AbortError") {
        return unavailable(`no answer within ${Math.min(FETCH_TIMEOUT_MS, left)} ms`);
      }
      console.error("arxiv-lookup: arxiv request failed:", err?.name, err?.message);
      return jsonResponse(502, { error: "arxiv_unreachable", detail: "Could not reach arXiv. Try again in a minute." });
    }
    if (resp.status !== 503 && resp.status !== 429) break;
    const wait = retryAfterMs(resp);
    const remaining = deadline - timing.now();
    if (attempt >= 1 || wait > RETRY_AFTER_CAP_MS || remaining - wait < MIN_ATTEMPT_MS) {
      return unavailable(`HTTP ${resp.status} after ${attempt + 1} attempt(s), retry-after ${wait} ms`);
    }
    await resp.body?.cancel?.().catch(() => {});
    await timing.sleep(wait);
  }

  if (!resp.ok) {
    return jsonResponse(resp.status, { error: "arxiv_error", status: resp.status });
  }

  // The timeout signal also covers the body: arXiv can send headers and then stall.
  let xml;
  try {
    xml = await resp.text();
  } catch (err) {
    if (err?.name === "TimeoutError" || err?.name === "AbortError") return unavailable("body stalled past the timeout");
    console.error("arxiv-lookup: arxiv body read failed:", err?.name, err?.message);
    return jsonResponse(502, { error: "arxiv_unreachable", detail: "Could not reach arXiv. Try again in a minute." });
  }
  return new Response(xml, {
    status: 200,
    headers: { "Content-Type": "application/atom+xml; charset=utf-8" },
  });
}
