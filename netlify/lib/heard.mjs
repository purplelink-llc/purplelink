/**
 * "How did you first hear about us?" Asked on the thank-you page (site/heard.js) since 2026-12-21, and before that on
 * Stripe's payment page, where the answer sits in the session's custom_fields. netlify/functions/sales.mjs reads both.
 *
 * Answers are counted by value, so never rename or reuse one; add new ones. YouTube and MacUpdate came 2026-10-27:
 * MacUpdate mirrors the DMG, so analytics miss it. LinkedIn came 2026-12-21. site/heard.js carries the same list; heard.test.mjs keeps them equal.
 */
export const HEARD_STORE = "heard";
export const HEARD_OPTIONS = [
  ["Search engine", "search"],
  ["AI assistant (ChatGPT and others)", "ai"],
  ["Reddit", "reddit"],
  ["LinkedIn", "linkedin"],
  ["YouTube", "youtube"],
  ["MacUpdate", "macupdate"],
  ["A directory or app list", "directory"],
  ["An email from Purplelink", "email"],
  ["A friend or colleague", "friend"],
  ["A university or library page", "library"],
  ["Other", "other"],
];
export const HEARD_CODES = HEARD_OPTIONS.map(([, code]) => code);

/** Map of checkout session id to answer code. The answer is in the key, so one listing reads them all. */
export async function heardAnswers(store) {
  const out = new Map();
  const { blobs } = await store.list();
  for (const { key } of blobs || []) {
    const [code, session] = String(key).split("/");
    if (session && HEARD_CODES.includes(code)) out.set(session, code);
  }
  return out;
}
