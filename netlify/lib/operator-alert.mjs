// A short operator alert email through Resend (the same ALERT_EMAIL_TO and RESEND_API_KEY the Stripe webhook uses).
// Never throws; returns true when the provider accepted it, false (and logs the subject) when it could not be sent.
const RESEND_API_URL = "https://api.resend.com/emails";
const FROM = "Purplelink Alerts <alerts@purplelink.llc>";

export async function alertOperator(label, subject, detail) {
  const apiKey = Netlify.env.get("RESEND_API_KEY");
  const to = Netlify.env.get("ALERT_EMAIL_TO");
  if (!apiKey || !to) { console.error(`${label}: operator alert not sent (RESEND_API_KEY or ALERT_EMAIL_TO unset): ${subject}`); return false; }
  try {
    const resp = await fetch(RESEND_API_URL, {
      signal: AbortSignal.timeout(5000), method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ from: FROM, to: [to], subject: `[purplelink.llc] ${subject}`, text: detail }),
    });
    if (!resp.ok) console.error(`${label}: operator alert failed (${resp.status}): ${subject}\n${detail}`);
    return resp.ok;
  } catch (err) {
    console.error(`${label}: operator alert failed: ${subject}\n${detail}\n${String(err).slice(0, 200)}`);
    return false;
  }
}
