#!/usr/bin/env python3
"""Checks for one built chess Short. Prints one JSON line per check and exits 1 if any fails.
usage: check-short.py --entry entry.json --track track.json --mp4 file.mp4 [--lufs -14]
needs python-chess, Pillow (use ~/.purplelink/chess-host/venv). The entry is the puzzle selector's record for the day."""
import argparse, json, subprocess, sys, tempfile, os, re
import chess
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("--entry", required=True); ap.add_argument("--track", required=True); ap.add_argument("--mp4", required=True)
ap.add_argument("--lufs", type=float, default=-14.0)
a = ap.parse_args()
e = json.load(open(a.entry)); t = json.load(open(a.track)); an = t["analysis"]; meta = t.get("meta") or {}
res = []
def check(name, ok, detail=""): res.append({"name": name, "ok": bool(ok), "detail": detail}); print(json.dumps(res[-1]), flush=True)

# 1. the puzzle: shown position equals the selector's, the line is legal, SAN and mate claims match
start = chess.Board(an["startFen"]); b = start.copy(); fens = [b.fen()]; sans = []
legal = True
for u in e["uci"].split():
    mv = chess.Move.from_uci(u)
    if mv not in b.legal_moves: legal = False; break
    sans.append(b.san(mv)); b.push(mv); fens.append(b.fen())
check("line legal", legal, " ".join(sans))
key = lambda f: " ".join(f.split()[:4])
check("shown position equals selector fen_puzzle", legal and key(fens[1]) == key(e["fen_puzzle"]), fens[1] if legal else "")
check("solution SAN equals selector", legal and sans[1:] == e["solution_san"], f"{sans[1:]} vs {e['solution_san']}")
check("mate claim matches board", b.is_checkmate() == bool(e["ends_in_mate"]), f"checkmate={b.is_checkmate()} selector={e['ends_in_mate']}")
mate_head = any("mate in" in l.lower() for l in meta.get("headline", []))
check("headline mate claim matches", mate_head == bool(e["ends_in_mate"]), " ".join(meta.get("headline", [])))
want = "White" if chess.Board(e["fen_puzzle"]).turn else "Black"
check("headline side matches", (meta.get("headline") or [""])[0].startswith(want), want)

# 2. every board event shows the position the line reaches at that ply
bad = [(x["t"], x["ply"]) for x in t["board"] if legal and key(fens[x["ply"]]).split()[0] != key(x["fen"]).split()[0]]
check("board matches python-chess at every event", legal and not bad, f"{len(t['board'])} events, mismatches {bad}")

# 3. the engine agrees with the puzzle line at every solver move (so the card never contradicts the voice-over)
dis = []
for i in range(2, len(an["plies"]), 2):  # solver moves are plies 2, 4, ...; the engine line shown at ply i-1 position must start with it
    prev = an["plies"][i - 1]; mv = an["plies"][i]["move"]["uci"]
    top = (prev.get("lines") or [{}])[0].get("uci", "") if prev.get("lines") else ""
    if top and top != mv: dis.append((i, mv, top))
check("engine agrees with the puzzle line", not dis or meta.get("chip") is False, f"disagreements {dis}; chip={'hidden' if meta.get('chip') is False else 'shown'}")

# 4. the file
def run(args): return subprocess.run(args, capture_output=True, text=True)
pr = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", a.mp4])
j = json.loads(pr.stdout); st = j["streams"][0]; dur = float(j["format"]["duration"])
check("size 1080x1920 at 30 fps", (st["width"], st["height"], st["r_frame_rate"]) == (1080, 1920, "30/1"), f"{st['width']}x{st['height']} {st['r_frame_rate']}")
check("under 60 s", dur < 60, f"{dur:.1f}s")
eb = run(["ffmpeg", "-nostats", "-i", a.mp4, "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr.split("Summary:")[-1]
m = re.search(r"I:\s+(-?[\d.]+) LUFS", eb); pk = re.search(r"Peak:\s+(-?[\d.]+) dBFS", eb)
lufs = float(m.group(1)) if m else None
check("loudness within 0.7 LU of target", lufs is not None and abs(lufs - a.lufs) <= 0.7, f"{lufs} LUFS (target {a.lufs}), peak {pk.group(1) if pk else '?'} dBFS")
check("peak below -1 dBFS", pk is not None and float(pk.group(1)) < -1.0, pk.group(1) if pk else "")

# 5. pixels: disclosure is on screen, and the engine card is hidden before the solve beat and shown after it
tmp = tempfile.mkdtemp(prefix="check-short-")
def frame(ts):
    f = os.path.join(tmp, f"{ts:.2f}.png"); run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ts:.3f}", "-i", a.mp4, "-frames:v", "1", f]); return Image.open(f).convert("RGB")
def bright(img, box, thr=150):
    c = img.crop(box); return sum(1 for px in c.getdata() if max(px) > thr)
reveal = float(t.get("revealAt") or 0)
check("revealAt is after the setup pause", reveal > 1.0, f"{reveal:.2f}s")
before = frame(max(0.3, reveal - 0.4)); after = frame(min(dur - 0.2, reveal + 1.4))
DIS = (48, 190, 640, 235)   # disclosure line under the headline
def near(img, box, rgb=(154, 160, 172), tol=14):  # pixels in the disclosure line's own colour, so the headline's pixels cannot stand in for it
    c = img.crop(box); return sum(1 for px in c.getdata() if all(abs(px[i] - rgb[i]) <= tol for i in range(3)))
one_line = len(" ".join(meta.get("headline", []))) <= 40
check("headline fits on one line", one_line, f"{len(' '.join(meta.get('headline', [])))} characters")
check("disclosure on screen", meta.get("disclosure") and near(before, DIS) > 120 and near(after, DIS) > 120, f"{meta.get('disclosure')!r} own-colour px {near(before, DIS)}/{near(after, DIS)}")
CHIP = (90, 712, 240, 772)  # score part of the engine chip on the host panel (left of the host's shoulders)
nb, na = bright(before, CHIP), bright(after, CHIP)
if meta.get("chip") is False:
    check("engine card hidden (chip off for this Short)", na <= 5, f"after solve beat {na}")
else:
    check("engine card does not reveal the answer before the solve beat", nb <= 5, f"bright px before {nb}")
    check("engine card shows after the solve beat", na >= 40, f"bright px after {na}")
sys.exit(0 if all(r["ok"] for r in res) else 1)
