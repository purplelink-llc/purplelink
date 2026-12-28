#!/usr/bin/env python3
"""Upload a RubbleFront release to the Netlify Blobs store "rubblefront-files".

    python3 scripts/upload_rubblefront.py 0.6.1 /path/to/artifacts/game [--dry-run]

Run it from a folder linked to the purplelink.llc Netlify site. Each zip is split into parts because the download
function cannot send more than 20 MB in one response. The parts go up first and the two manifests last, so buyers
keep getting the previous version until everything is there. Old parts stay in the store; delete them by hand.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

STORE = "rubblefront-files"
PART_SIZE = 8_000_000
# manifest name -> source file name in the artifacts folder
SOURCES = {"windows": "RubbleFront-{v}-win-x86_64.zip", "macos": "RubbleFront-{v}-mac.zip"}


def blob_set(key: str, path: Path, dry_run: bool) -> None:
    cmd = ["netlify", "blobs:set", STORE, key, "--input", str(path), "--force"]
    print(" ".join(cmd))
    if not dry_run:
        subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("version", help="for example 0.6.1")
    ap.add_argument("artifacts", type=Path, help="folder holding the two release zips")
    ap.add_argument("--dry-run", action="store_true", help="check and print the commands, upload nothing")
    args = ap.parse_args()

    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        sys.exit("version must look like 0.6.1")
    sources = {k: args.artifacts / v.format(v=args.version) for k, v in SOURCES.items()}
    missing = [str(p) for p in sources.values() if not p.is_file()]
    if missing:
        sys.exit("missing: " + ", ".join(missing))

    sums_file = args.artifacts / "SHA256SUMS.txt"
    sums = {}
    if sums_file.is_file():
        for line in sums_file.read_text().splitlines():
            if line.split():
                sums[line.split()[-1].lstrip("*").rsplit("/", 1)[-1]] = line.split()[0]

    with tempfile.TemporaryDirectory() as tmp:
        manifests = []
        for platform, src in sources.items():
            data = src.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if sums and sums.get(src.name) != digest:
                sys.exit(f"{src.name} does not match {sums_file.name}")
            name = f"RubbleFront-{args.version}-{platform}.zip"
            count = (len(data) + PART_SIZE - 1) // PART_SIZE
            if count > 100:
                sys.exit(f"{src.name} is too large for 100 parts")
            print(f"# {name}: {len(data)} bytes, {count} parts, sha256 {digest}")
            for i in range(count):
                part = Path(tmp) / f"{name}.part{i:02d}"
                part.write_bytes(data[i * PART_SIZE:(i + 1) * PART_SIZE])
                blob_set(part.name, part, args.dry_run)
            manifest = Path(tmp) / f"{platform}.json"
            manifest.write_text(json.dumps({"version": args.version, "file": name, "size": len(data),
                                            "partSize": PART_SIZE, "parts": count, "sha256": digest}))
            manifests.append(manifest)
        for manifest in manifests:
            blob_set(manifest.name, manifest, args.dry_run)
    print("dry run, nothing uploaded" if args.dry_run else "uploaded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
