// Unsubscribe from the Purplelink newsletter. The token is an HMAC of the address (netlify/lib/newsletter.mjs).
//
//   GET/HEAD  shows a page with an "Unsubscribe" button and changes nothing. University and corporate mail scanners
//             open every link in a message, and the suppression is permanent, so a plain GET must not act.
//   POST      acts. Two callers:
//             - the button on the GET page (form post): answers with the "You are unsubscribed" page;
//             - a mail client's RFC 8058 one-click (body "List-Unsubscribe=One-Click"): answers with JSON.
//
// A valid token deletes the record and stores a suppression keyed by a hash of the address, so a later purchase does
// not add it back. The pages say the same thing for any token, so a link reveals nothing about who is on the list.
import { getStore } from "@netlify/blobs";
import { escapeHtml, page } from "../lib/fn-page.mjs";
import {
  NEWSLETTER_STORE, NEWSLETTER_UNSUB_STORE, unsubscribeNewsletter, verifyNewsletterUnsubscribeToken,
} from "../lib/newsletter.mjs";
import { readBodyText } from "../lib/body.mjs";

const JSON_HEADERS = { "Content-Type": "application/json", "Cache-Control": "no-store" };

async function isOneClick(request) {
  const body = (await readBodyText(request)) ?? "";
  return new URLSearchParams(body.slice(0, 2000)).get("List-Unsubscribe") === "One-Click";
}

export default async function handler(request) {
  if (request.method !== "GET" && request.method !== "HEAD" && request.method !== "POST") {
    return new Response("method_not_allowed", { status: 405, headers: { Allow: "GET, HEAD, POST" } });
  }
  const token = new URL(request.url).searchParams.get("u") || "";
  const email = verifyNewsletterUnsubscribeToken(token, process.env.SUBSCRIBE_SECRET);

  if (request.method !== "POST") {
    return page("Unsubscribe", "Unsubscribe from the newsletter",
      `<p class="post-lede">Stop sending the Purplelink newsletter to ${email ? escapeHtml(email) : "this address"}?</p>
      <form method="post" action="/.netlify/functions/newsletter-unsubscribe?u=${encodeURIComponent(token)}">
        <button type="submit" class="btn btn-primary">Unsubscribe</button>
      </form>
      <p>Order emails (receipts, license keys, download links) are not affected.</p>`);
  }

  const oneClick = await isOneClick(request);
  if (email) {
    try {
      await unsubscribeNewsletter(email, { list: getStore(NEWSLETTER_STORE), unsub: getStore(NEWSLETTER_UNSUB_STORE) });
    } catch (_) {
      console.error("newsletter-unsubscribe: write failed");
      if (oneClick) return new Response(JSON.stringify({ error: "server_error" }), { status: 500, headers: JSON_HEADERS });
      return page("Try again", "Something went wrong",
        '<p class="post-lede">That could not be saved just now. Try again in a minute, or reply to the newsletter with the word stop.</p>', 500);
    }
  }
  if (oneClick) return new Response(JSON.stringify({ ok: true }), { status: 200, headers: JSON_HEADERS });
  return page("Unsubscribed", "You are unsubscribed",
    `<p class="post-lede">${email ? escapeHtml(email) + " will" : "This address will"} get no more issues of the Purplelink newsletter. A future purchase will not add it back.</p>
    <p>Order emails (receipts, license keys, download links) are not affected.</p>
    <p><a href="/">Back to the site</a></p>`);
}
