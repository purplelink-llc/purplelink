#!/usr/bin/env python3
"""Upload the free book's files to the private `garden-files` Blobs store, which netlify/functions/garden-download.mjs serves at
/garden/files/. An upload is live within five minutes and needs no build.

  python3 scripts/garden_book_upload.py BOOK.pdf BOOK.epub garden-brain.yaml
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from photo_wallpapers import ROOT, SITE_ID, netlify_token

KEYS = {".pdf": "the-self-running-garden.pdf", ".epub": "the-self-running-garden.epub", ".yaml": "garden-brain.yaml"}
SCRIPT = """
const { createRequire } = await import("node:module");
const { readFile } = await import("node:fs/promises");
const { getStore } = await import(createRequire(process.env.PL_ROOT + "/package.json").resolve("@netlify/blobs"));
const store = getStore({ name: "garden-files", siteID: process.env.PL_SITE_ID, token: process.env.PL_TOKEN });
for (const [key, file] of JSON.parse(process.env.PL_FILES)) {
  const body = await readFile(file);
  await store.set(key, body, { metadata: { size: body.byteLength } });
  console.log(`uploaded ${key} (${Math.round(body.byteLength / 1024)} KB)`);
}
"""


def main() -> None:
    files = [Path(a).resolve() for a in sys.argv[1:]]
    if not files or any(f.suffix not in KEYS or not f.is_file() for f in files):
        sys.exit(__doc__)
    env = dict(os.environ, PL_ROOT=str(ROOT), PL_SITE_ID=SITE_ID, PL_TOKEN=netlify_token(),
               PL_FILES=json.dumps([[KEYS[f.suffix], str(f)] for f in files]))
    subprocess.run(["node", "--input-type=module", "-e", SCRIPT], env=env, check=True)


if __name__ == "__main__":
    main()
