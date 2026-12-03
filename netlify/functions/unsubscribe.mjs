/**
 * /.netlify/functions/unsubscribe?email=...&token=...
 *
 * Token is HMAC-SHA256(SUBSCRIBE_SECRET, email), minted by the digest mailer (backend/digest/mailer.py)
 * and stored on each subscriber record.
 *
 *   GET   Shows a confirm page with one button. It changes nothing, so a mail scanner or link prefetch
 *         that follows the link cannot unsubscribe anyone or cancel a paid subscription. Every link
 *         already sent keeps working: it lands on this page.
 *   POST  Unsubscribes. Used by the confirm page's button (form post) and by RFC 8058 one-click
 *         (List-Unsubscribe-Post: List-Unsubscribe=One-Click, posted by the mail client to the same URL
 *         with the email and token in the query string; no page is needed). Removes the subscriber from
 *         the Netlify Blobs store and shows a confirmation page.
 *
 * This is the ONLY unsubscribe link every digest email carries, regardless
 * of tier: free, legacy, and paid subscribers all get the same link. A
 * paid subscriber (tier: "paid", stripe_subscription_id set by
 * stripe-webhook.mjs on checkout.session.completed) has a real, billing
 * Stripe subscription behind their record. If we just deleted the record,
 * they'd stop receiving email but Stripe would keep charging them with no
 * remaining link between the orphaned subscription and a person, so a POST
 * cancels the Stripe subscription first for paid-tier subscribers.
 * Billing details are handled separately by subscription-portal.mjs.
 *
 * Required env vars: SUBSCRIBE_SECRET, STRIPE_SECRET_KEY
 */
import { getStore } from "@netlify/blobs"
import { createHmac, timingSafeEqual } from "node:crypto"
import { escapeHtml, page } from "../lib/fn-page.mjs"
import { stripeFetchAny } from "../lib/stripe-account.mjs"

const STRIPE_API = "https://api.stripe.com/v1"

// Cancel the Stripe subscription behind a paid-tier record. Returns true only when the subscription is known to be
// cancelled (Stripe accepted the DELETE, or the subscription is already cancelled or gone). Anything else (no key,
// network error, Stripe 429/5xx) returns false: the caller still stops the emails, but keeps the subscription id
// and alerts the operator, instead of deleting the only record of a subscription that may still bill. Every failure
// is logged.
async function cancelStripeSubscription(subscriptionId) {
  const secretKey = process.env.STRIPE_SECRET_KEY
  if (!secretKey) {
    console.error(`unsubscribe: STRIPE_SECRET_KEY not set, cannot cancel subscription ${subscriptionId}`)
    return false
  }
  const url = `${STRIPE_API}/subscriptions/${subscriptionId}`
  try {
    // The subscription is in whichever Stripe account sold it: stripeFetchAny tries each key.
    const resp = await stripeFetchAny(url, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${secretKey}` },
    })
    if (resp.ok) return true
    const detail = await resp.text().catch(() => "")
    console.error(`unsubscribe: Stripe cancellation failed for ${subscriptionId}: ${resp.status} ${detail.slice(0, 300)}`)
    if (resp.status === 429 || resp.status >= 500) return false
    // A 4xx may mean it is already cancelled or no longer exists: check before calling it a failure.
    const check = await stripeFetchAny(url, { headers: { Authorization: `Bearer ${secretKey}` } })
    if (check.status === 404) return true
    if (check.ok) {
      const sub = await check.json().catch(() => ({}))
      if (sub.status === "canceled" || sub.status === "incomplete_expired") return true
    }
    return false
  } catch (err) {
    console.error(`unsubscribe: Stripe cancellation errored for ${subscriptionId}:`, err)
    return false
  }
}

// Tell the operator by email (the same Resend key and ALERT_EMAIL_TO the Stripe webhook uses). Never throws; a
// failure is logged with the detail so the log still has it.
async function alertOperator(subject, detail) {
  const apiKey = process.env.RESEND_API_KEY
  const to = process.env.ALERT_EMAIL_TO
  if (!apiKey || !to) {
    console.error(`unsubscribe: operator alert not sent (RESEND_API_KEY or ALERT_EMAIL_TO unset): ${subject}\n${detail}`)
    return
  }
  try {
    const resp = await fetch("https://api.resend.com/emails", {
      method: "POST",
      signal: AbortSignal.timeout(3000),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: "Purplelink Alerts <alerts@purplelink.llc>", to: [to], subject: `[purplelink.llc] ${subject}`, text: detail }),
    })
    if (!resp.ok) console.error(`unsubscribe: operator alert failed (${resp.status}): ${subject}\n${detail}`)
  } catch (err) {
    console.error(`unsubscribe: operator alert errored (${String(err).slice(0, 120)}): ${subject}\n${detail}`)
  }
}

function tryAgainPage(email) {
  return page(
    "Try again", "We could not unsubscribe you just now",
    `<p class="post-lede">Nothing has changed yet for ${escapeHtml(email)}: we could not reach our subscription records or the payment processor. Please try the link again in a minute. If it keeps failing, reply to any Daily Digest email and we will cancel it by hand.</p><p><a href="/blog/">Back to the blog</a></p>`,
    503,
  )
}

export default async function handler(request) {
  if (request.method !== "GET" && request.method !== "HEAD" && request.method !== "POST") {
    return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD, POST" } })
  }
  const url = new URL(request.url)
  let email = (url.searchParams.get("email") ?? "").toLowerCase().trim()
  let token = url.searchParams.get("token") ?? ""

  // The confirm page's form posts the same two fields in the body; one-click posts carry them in the URL.
  if (request.method === "POST") {
    const body = Object.fromEntries(new URLSearchParams(await request.text().catch(() => "")))
    if (typeof body.email === "string" && body.email) email = body.email.toLowerCase().trim()
    if (typeof body.token === "string" && body.token) token = body.token
  }

  const secret = process.env.SUBSCRIBE_SECRET
  if (!secret || !email || !token) {
    return page(
      "Invalid link", "Invalid link",
      "<p>This unsubscribe link is missing required parameters.</p><p><a href='/blog/'>Back to the blog</a></p>",
      400,
    )
  }

  const expected = createHmac("sha256", secret).update(email).digest("hex")

  let valid = false
  try {
    if (token.length === expected.length) {
      valid = timingSafeEqual(Buffer.from(expected), Buffer.from(token))
    }
  } catch {
    valid = false
  }

  if (!valid) {
    return page(
      "Invalid link", "Invalid link",
      "<p>This unsubscribe link is not valid. It may have been altered.</p><p><a href='/blog/'>Back to the blog</a></p>",
      400,
    )
  }

  if (request.method !== "POST") {
    return page(
      "Unsubscribe", "Unsubscribe from the Daily Digest",
      `<p class="post-lede">Stop Daily Digest emails to ${escapeHtml(email)}? If you have a paid subscription, this also cancels it and stops billing.</p>
      <form method="post" action="/.netlify/functions/unsubscribe">
        <input type="hidden" name="email" value="${escapeHtml(email)}">
        <input type="hidden" name="token" value="${escapeHtml(token)}">
        <button type="submit" class="btn btn-primary">Unsubscribe</button>
      </form>
      <p><a href="/blog/">Keep my subscription</a></p>`,
    )
  }

  const store = getStore("subscribers")

  let record = null
  let raw = null
  try {
    raw = await store.get(email)
  } catch (err) {
    // The record may hold a paid subscription: deleting blind would stop emails but keep billing. Ask for a retry,
    // and tell the operator (a one-click unsubscribe from a mail client never sees this page or retries).
    console.error(`unsubscribe: failed to read record for ${email}:`, err)
    await alertOperator("Unsubscribe could not read a subscriber record",
      `email=${email}\nerror=${String(err).slice(0, 200)}\n\nNothing was changed. Remove this address from the Daily ` +
        `Digest by hand and, if it has a paid subscription, cancel it in Stripe.`)
    return tryAgainPage(email)
  }
  try {
    record = raw ? JSON.parse(raw) : null
  } catch (err) {
    console.error(`unsubscribe: failed to parse record for ${email}:`, err)
  }

  if (record && record.tier === "paid" && record.stripe_subscription_id) {
    const cancelled = await cancelStripeSubscription(record.stripe_subscription_id)
    if (!cancelled) {
      // Emails stop as asked, but the subscription id is kept (store "subscribers-cancel-pending") and the operator
      // is told, so billing does not continue with no record of it. The page says plainly what happened.
      try {
        await getStore("subscribers-cancel-pending").set(email, JSON.stringify({ ...record, cancelFailedAt: new Date().toISOString() }))
      } catch (err) {
        console.error(`unsubscribe: could not keep the pending cancel for ${email}:`, err)
      }
      await alertOperator("Unsubscribe could not cancel a paid subscription",
        `email=${email}\nsubscription=${record.stripe_subscription_id}\ncustomer=${record.stripe_customer_id || ""}\n\n` +
          `The person unsubscribed and no longer gets the Daily Digest, but Stripe did not confirm the cancel. ` +
          `Cancel this subscription in Stripe by hand. The record is kept in the subscribers-cancel-pending store.`)
      await store.delete(email)
      return page(
        "Unsubscribed", "Unsubscribed",
        `<p class="post-lede">You've been removed from the Daily Digest. No more emails will be sent to ${escapeHtml(email)}.</p><p>We could not cancel your paid subscription automatically just now. We have been notified and will cancel it by hand.</p><p><a href="/blog/">Back to the blog</a></p>`,
      )
    }
  }

  await store.delete(email)

  return page(
    "Unsubscribed", "Unsubscribed",
    `<p class="post-lede">You've been removed from the Daily Digest. No more emails will be sent to ${escapeHtml(email)}.</p><p><a href="/blog/">Back to the blog</a></p>`,
  )
}
