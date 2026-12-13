// body.mjs: read a request body with a size cap. request.json() and request.text() buffer whatever the
// caller sends (the platform allows a few MB), so public handlers read through these instead.
// An over-size, unreadable or malformed body gives the same result as an empty one: null, "" or {}.

export const MAX_FORM_BYTES = 16 * 1024;
export const MAX_JSON_BYTES = 16 * 1024;

// Text of the body, or null when it is larger than maxBytes (checked on the declared length and again
// while reading, so a missing or false Content-Length does not get past it).
export async function readBodyText(request, maxBytes = MAX_FORM_BYTES) {
  const declared = Number.parseInt(request.headers.get("content-length") || "0", 10);
  if (declared > maxBytes) return null;
  if (!request.body) return "";
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let total = 0;
  let text = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel().catch(() => {});
        return null;
      }
      text += decoder.decode(value, { stream: true });
    }
    return text + decoder.decode();
  } catch {
    return null;
  }
}

// Parsed JSON body, or null when it is too large, unreadable or not valid JSON.
export async function readJson(request, maxBytes = MAX_JSON_BYTES) {
  const text = await readBodyText(request, maxBytes);
  if (text === null) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

// URL-encoded form body as a plain object; {} when too large or unreadable.
export async function readForm(request, maxBytes = MAX_FORM_BYTES) {
  const text = await readBodyText(request, maxBytes);
  return text === null ? {} : Object.fromEntries(new URLSearchParams(text));
}
