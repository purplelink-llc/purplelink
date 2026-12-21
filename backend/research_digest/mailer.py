"""Email Ben a review copy after the weekly roundup auto-publishes, and
(separately) queue the roundup for the Lift While You Lose subscriber list.

The review email uses Resend (same verified sender as the site's purchase
emails: purplelink.llc). This is the 'auto-publish, then flag to review'
path: the post is already live; this message lets Ben spot-check and pull
or fix anything that reads wrong.

The subscriber email goes through the site's own list (Netlify Blobs + Resend,
muscleonglp-site netlify/functions/lib/list.mjs) since Buttondown disabled the
account on 2026-12-05. `notify_subscribers` queues it with the site's
list-broadcast endpoint and a 24 h delay; the site's hourly sender sends it
once that passes, so the review window has elapsed before the list sees it.
The review email says how to cancel the queued send.
"""
from __future__ import annotations

import html
import logging
from datetime import timedelta

from .models import WeeklyDigest
from .renderer import post_url
from .reddit import build_body, build_title

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"
FROM_ADDRESS = "Lift While You Lose <guides@purplelink.llc>"
REVIEW_TO = "ben@purplelink.llc"

LIST_BROADCAST_URL = "https://liftwhileyoulose.com/.netlify/functions/list-broadcast"
SUBSCRIBER_SEND_DELAY = timedelta(hours=24)


def broadcast_id(digest: WeeklyDigest) -> str:
    return f"roundup-{digest.slug}"


async def notify_review(client, digest: WeeklyDigest, resend_key: str,
                        updated_articles: list[str] | None = None) -> bool:
    if not resend_key:
        logger.info("mailer: no RESEND_API_KEY; skipping review email")
        return False
    url = post_url(digest.slug)
    e = html.escape
    updated_articles = updated_articles or []
    # The evergreen updates auto-publish, so the review email is where they get
    # a human look. Say how to pull one, as the roundup note below does.
    evergreen_block = (
        '<p style="font-weight:600;margin:24px 0 6px">Evergreen articles updated</p><ul style="padding-left:18px">'
        + "".join(f'<li><a href="{e(u)}#newer-research">{e(u)}</a></li>' for u in updated_articles)
        + '</ul><p style="font-size:13px;color:#8a9993">To pull an entry, delete it from <code>research/evergreen.json</code>; the next run re-renders the section.</p>'
        if updated_articles else
        '<p style="font-size:13px;color:#8a9993;margin-top:24px">No evergreen article matched this week\'s papers.</p>'
    )
    rows = "".join(
        f'<li style="margin-bottom:10px"><a href="{e(it.paper.url)}">{e(it.paper.title)}</a>'
        f'<br><span style="color:#8a9993;font-size:13px">{e(it.paper.venue)} &middot; '
        f'relevance {it.relevance}/3{" &middot; preprint" if it.paper.is_preprint else ""}</span></li>'
        for it in digest.items
    )
    # Reddit closed self-serve Data API app creation in 2026 (Responsible Builder
    # Policy), so the cross-post cannot be automated without a manual approval we
    # do not have. Ship the paste-ready post in this email instead: it is a
    # 20-second copy-paste, and a human posting reads better in a small community
    # than a bot feed anyway. If API access is ever granted, reddit.post_roundup
    # takes over and this section becomes a fallback.
    r_title = build_title(digest)
    r_body = build_body(digest)
    reddit_block = f"""
  <hr style="border:none;border-top:1px solid #dde7e3;margin:28px 0">
  <p style="font-weight:600;margin-bottom:6px">Paste-ready post for r/GLP_Research</p>
  <p style="font-size:13px;color:#8a9993;margin-top:0">Title, then body. Post as a text post.</p>
  <p style="font-size:13px;font-weight:600;margin-bottom:4px">Title</p>
  <pre style="white-space:pre-wrap;word-break:break-word;background:#f4f8f6;border:1px solid #dde7e3;border-radius:10px;padding:12px 14px;font-size:13px;margin:0 0 14px">{e(r_title)}</pre>
  <p style="font-size:13px;font-weight:600;margin-bottom:4px">Body</p>
  <pre style="white-space:pre-wrap;word-break:break-word;background:#f4f8f6;border:1px solid #dde7e3;border-radius:10px;padding:12px 14px;font-size:13px;margin:0">{e(r_body)}</pre>
"""
    body = f"""<div style="font-family:-apple-system,sans-serif;max-width:560px;margin:0 auto;color:#1b2420">
  <h2 style="color:#2f6f5e">Weekly research roundup is live</h2>
  <p>The {e(digest.week_label)} roundup auto-published with {digest.count} papers. It is already public, so please skim it and pull or edit anything that reads wrong.</p>
  <p style="margin:22px 0"><a href="{url}" style="background:#2f6f5e;color:#fff;padding:12px 24px;border-radius:100px;text-decoration:none;font-weight:600">Review the live post</a></p>
  <p style="font-weight:600;margin-bottom:6px">Papers included:</p>
  <ol style="padding-left:18px">{rows}</ol>
  {evergreen_block}
  {reddit_block}
  <p style="font-size:13px;color:#8a9993;margin-top:24px">To pull a post, delete <code>research/{e(digest.slug)}/</code> from the repo (Netlify redeploys). Each summary is drawn from the abstract only.</p>
  <p style="font-size:13px;color:#8a9993">The subscriber email for this roundup goes out about 24 hours after this message. To stop it, cancel broadcast <code>{e(broadcast_id(digest))}</code>: POST <code>{{"action":"cancel","id":"{e(broadcast_id(digest))}"}}</code> to the site's list-broadcast function with the LWYL_BROADCAST_SECRET bearer token.</p>
</div>"""

    text = (f"Weekly research roundup live: {digest.week_label} ({digest.count} papers).\n"
            f"Review: {url}\n\n" +
            "\n".join(f"- {it.paper.title} ({it.paper.venue}) {it.paper.url}" for it in digest.items)
            + "\n\nEvergreen articles updated:\n"
            + ("\n".join(f"- {u}#newer-research" for u in updated_articles) or "- none this week")
            + f"\n\n--- paste-ready post for r/GLP_Research ---\n\n{r_title}\n\n{r_body}\n"
            + f"\nThe subscriber email goes out about 24 hours after this. To stop it, cancel broadcast {broadcast_id(digest)}.\n")
    try:
        resp = await client.post(
            RESEND_API_URL,
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json={"from": FROM_ADDRESS, "to": [REVIEW_TO], "reply_to": REVIEW_TO,
                  "subject": f"[Lift While You Lose] Roundup live: {digest.week_label}, please review",
                  "html": body, "text": text},
            timeout=30.0,
        )
        if not resp.is_success:  # httpx Response has is_success, not .ok
            logger.warning("mailer: resend http %s: %s", resp.status_code, resp.text[:200])
            return False
        return True
    except Exception as exc:
        logger.warning("mailer: send failed: %s", exc)
        return False


def subscriber_email_html(digest: WeeklyDigest) -> str:
    """Email-native HTML for the subscriber broadcast — plain inline styles,
    no external stylesheet (email clients don't load one), and none of the
    page chrome (nav, footer, JSON-LD) that render_post_html builds for a
    browser. Kept in mailer.py rather than renderer.py since it renders for
    an inbox, not the site."""
    e = html.escape
    url = post_url(digest.slug)
    items = "".join(
        f'<li style="margin-bottom:18px">'
        f'<a href="{e(it.paper.url)}" style="color:#2f6f5e;font-weight:600">{e(it.paper.title)}</a>'
        f'<br><span style="color:#8a9993;font-size:13px">{e(it.paper.venue)}'
        f'{" &middot; preprint" if it.paper.is_preprint else ""}</span>'
        f'<p style="margin:8px 0 0;font-size:14px">{e(it.summary)}</p>'
        f'<p style="margin:6px 0 0;font-size:14px;color:#45524c">{e(it.why_it_matters)}</p>'
        f'</li>'
        for it in digest.items
    )
    return f"""<div style="font-family:-apple-system,sans-serif;max-width:560px;margin:0 auto;color:#1b2420">
  <h2 style="color:#2f6f5e">GLP-1 &amp; Muscle Research Roundup: {e(digest.week_label)}</h2>
  <p>{e(digest.intro)}</p>
  <ol style="padding-left:18px">{items}</ol>
  <p style="margin:28px 0"><a href="{url}" style="background:#2f6f5e;color:#fff;padding:12px 24px;border-radius:100px;text-decoration:none;font-weight:600">Read this week's roundup &rarr;</a></p>
  <p style="font-size:13px;color:#8a9993;margin-top:24px">Every summary is drawn from the paper's abstract. This is research literacy, not medical advice. Talk to your prescriber about anything here.</p>
</div>"""


def subscriber_email_text(digest: WeeklyDigest) -> str:
    """Plain-text part of the subscriber email (the site adds the unsubscribe
    link and postal line to both parts)."""
    lines = [f"GLP-1 & Muscle Research Roundup: {digest.week_label}", "", digest.intro, ""]
    for n, it in enumerate(digest.items, 1):
        pre = ", preprint" if it.paper.is_preprint else ""
        lines += [f"{n}. {it.paper.title} ({it.paper.venue}{pre})", f"   {it.paper.url}",
                  f"   {it.summary}", f"   {it.why_it_matters}", ""]
    lines += [f"Read this week's roundup: {post_url(digest.slug)}", "",
              "Every summary is drawn from the paper's abstract. This is research literacy, "
              "not medical advice. Talk to your prescriber about anything here."]
    return "\n".join(lines)


async def notify_subscribers(client, digest: WeeklyDigest, broadcast_secret: str) -> bool:
    """Queue the roundup on the site's email list, to send SUBSCRIBER_SEND_DELAY
    from now so Ben's review window (notify_review, above) has elapsed first.
    Never raises: an outage or a missing secret must not fail the run; the site
    is already published and Ben's review copy already went out."""
    if not broadcast_secret:
        logger.info("mailer: no LWYL_BROADCAST_SECRET; skipping subscriber email")
        return False
    try:
        resp = await client.post(
            LIST_BROADCAST_URL,
            headers={"Authorization": f"Bearer {broadcast_secret}", "Content-Type": "application/json"},
            json={
                "action": "queue",
                "id": broadcast_id(digest),
                "subject": f"GLP-1 & Muscle Research Roundup: {digest.week_label}",
                "html": subscriber_email_html(digest),
                "text": subscriber_email_text(digest),
                "delayHours": SUBSCRIBER_SEND_DELAY.total_seconds() / 3600,
            },
            timeout=30.0,
        )
        if resp.status_code != 200:
            logger.warning("mailer: list-broadcast http %s: %s", resp.status_code, resp.text[:200])
            return False
        logger.info("mailer: subscriber email queued as %s", broadcast_id(digest))
        return True
    except Exception as exc:
        logger.warning("mailer: list-broadcast failed: %s", exc)
        return False
