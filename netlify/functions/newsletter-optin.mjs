// Join the Purplelink newsletter from the link in a purchase email (netlify/lib/newsletter.mjs, newsletterOptinOffer).
//
//   GET/HEAD  shows a page with a "Join" button and changes nothing. Mail scanners open every link in a message, and
//             nobody may be added by a scanner.
//   POST      the button: a valid token adds the address as "confirmed" (the owner asked, from their own inbox), which
//             also clears an earlier unsubscribe. Answers with the "You are on the list" page.
//
// The pages say the same thing for any token, so a link reveals nothing about who is on the list.
import { getStore } from "@netlify/blobs";
import { escapeHtml, page } from "../lib/fn-page.mjs";
import {
  NEWSLETTER_STORE, NEWSLETTER_UNSUB_STORE, addConfirmedSubscriber, verifyNewsletterOptinToken,
} from "../lib/newsletter.mjs";

export default async function handler(request) {
  if (request.method !== "GET" && request.method !== "HEAD" && request.method !== "POST") {
    return new Response("method_not_allowed", { status: 405, headers: { Allow: "GET, HEAD, POST" } });
  }
  const token = new URL(request.url).searchParams.get("u") || "";
  const email = verifyNewsletterOptinToken(token, process.env.SUBSCRIBE_SECRET);

  if (request.method !== "POST") {
    return page("Join the newsletter", "Join the Purplelink newsletter",
      `<p class="post-lede">About once a month: new versions, fixes and any sale. Send it to ${email ? escapeHtml(email) : "this address"}?</p>
      <form method="post" action="/.netlify/functions/newsletter-optin?u=${encodeURIComponent(token)}">
        <button type="submit" class="btn btn-primary">Join</button>
      </form>
      <p>Every issue has a one-click unsubscribe link.</p>`);
  }

  if (email) {
    try {
      await addConfirmedSubscriber(email, "purchase-email-optin",
        { list: getStore(NEWSLETTER_STORE), unsub: getStore(NEWSLETTER_UNSUB_STORE) });
    } catch (_) {
      console.error("newsletter-optin: write failed");
      return page("Try again", "Something went wrong",
        '<p class="post-lede">That could not be saved just now. Try the button again in a minute.</p>', 500);
    }
  }
  return page("You are on the list", "You are on the list",
    `<p class="post-lede">${email ? escapeHtml(email) + " will" : "This address will"} get the Purplelink newsletter, about once a month. Every issue has a one-click unsubscribe link.</p>
    <p><a href="/">Back to the site</a></p>`);
}
