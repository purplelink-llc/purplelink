// The synthetic-probe header: x-pl-synthetic: <PL_SYNTHETIC_SECRET>. True only when the env var is set (16 characters or
// more) and the header equals it, compared in constant time. Unset means no request is ever synthetic.
import { safeEqual } from "./auth.mjs";

export function isSynthetic(request) {
  const secret = (typeof Netlify !== "undefined" && Netlify.env.get("PL_SYNTHETIC_SECRET")) || "";
  if (secret.length < 16) return false;
  const given = request.headers.get("x-pl-synthetic");
  return !!given && safeEqual(given, secret);
}
