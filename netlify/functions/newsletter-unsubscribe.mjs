// One-click unsubscribe from the Purplelink newsletter. GET shows a short page; POST is RFC 8058
// List-Unsubscribe-Post. The token is an HMAC of the address (netlify/lib/newsletter.mjs). A valid token deletes the
// record and stores a suppression keyed by a hash of the address, so a later purchase does not add it back. The page
// says the same thing for any token, so a link reveals nothing about who is on the list.
import { getStore } from "@netlify/blobs";
import { escapeHtml, page } from "../lib/fn-page.mjs";
import {
  NEWSLETTER_STORE, NEWSLETTER_UNSUB_STORE, unsubscribeNewsletter, verifyNewsletterUnsubscribeToken,
} from "../lib/newsletter.mjs";

const JSON_HEADERS = { "Content-Type": "application/json", "Cache-Control": "no-store" };

export default async function handler(request) {
  const oneClick = request.method === "POST";
  if (request.method !== "GET" && request.method !== "HEAD" && !oneClick) {
    return new Response("method_not_allowed", { status: 405, headers: { Allow: "GET, HEAD, POST" } });
  }
  const token = new URL(request.url).searchParams.get("u") || "";
  const email = verifyNewsletterUnsubscribeToken(token, process.env.SUBSCRIBE_SECRET);
  if (email && request.method !== "HEAD") {
    try {
      await unsubscribeNewsletter(email, { list: getStore(NEWSLETTER_STORE), unsub: getStore(NEWSLETTER_UNSUB_STORE) });
    } catch (_) {
      console.error("newsletter-unsubscribe: write failed");
      if (oneClick) return new Response(JSON.stringify({ error: "server_error" }), { status: 500, headers: JSON_HEADERS });
      return page("Try again", "Something went wrong",
        '<p class="post-lede">That could not be saved just now. Try the link again in a minute, or reply to the newsletter with the word stop.</p>', 500);
    }
  }
  if (oneClick) return new Response(JSON.stringify({ ok: true }), { status: 200, headers: JSON_HEADERS });
  return page("Unsubscribed", "You are unsubscribed",
    `<p class="post-lede">${email ? escapeHtml(email) + " will" : "This address will"} get no more issues of the Purplelink newsletter. A future purchase will not add it back.</p>
    <p>Order emails (receipts, license keys, download links) are not affected.</p>
    <p><a href="/">Back to the site</a></p>`);
}
