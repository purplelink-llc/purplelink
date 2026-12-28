#!/usr/bin/env python3
"""Write the "one move" Shorts for Lift While You Lose: five moves, three episodes each, fifteen in all.

    python3 make_moves.py --list                      # order, slug, title
    python3 make_moves.py --slug SLUG --date YYYY-MM-DD --out FILE [--start-url URL] [--guides-url URL]

Every spoken instruction is taken from https://liftwhileyoulose.com/start/. Each fact carries the page's own words in
`quote`. Re-read that page on the day, and stop if a quote is no longer on it (--check HTMLFILE does the comparison).
"""
import argparse, html, json, re, sys

URL = "https://liftwhileyoulose.com/start/"
ASK = "Have a health condition, a recent fall or surgery? Ask your clinician first."
END = "The full session is free at lift while you lose dot com. This is education, not medical advice."
RESERVE = ("Stop while you could still do two or three more.", "End each set while you could still do two or three more.")
EIGHT = "Your first session is one set of 8 for each move."

M = {
 "chair": dict(name="Stand up from a chair",
  hook="One solid chair. One strength move for your legs.",
  how=[("Sit near the front, with your feet flat.", "Sit near the front of a solid chair that will not slide. Put your feet flat, hip-width apart."),
       ("Lean forward a little and stand up slowly. Then sit back down slowly.", "Lean forward a little and stand up slowly. Look ahead.")],
  easier=("Too hard? Use your hands to help you up, or put a firm cushion on the seat.", "Use your hands to help you up, or put a firm cushion on the seat."),
  harder=("Too easy? Take three seconds to sit down.", "Take three seconds to sit down, or hug the backpack to your chest."),
  ready=("Pick a solid chair that will not slide. Sit near the front, feet flat.", "Sit near the front of a solid chair that will not slide. Put your feet flat, hip-width apart.")),
 "wall": dict(name="Wall push-up",
  hook="Cannot do a push-up on the floor? Use a wall.",
  how=[("Stand at arm's length. Put your hands flat on the wall at chest height.", "Stand at arm's length from a wall. Put your hands flat on it at chest height."),
       ("Keep your body straight. Bend your elbows until your chest is close to the wall. Push slowly back.", "Keep your body straight and bend your elbows until your chest is close to the wall.")],
  easier=("Too hard? Stand closer to the wall.", "Stand closer to the wall."),
  harder=("Too easy? Step your feet further back, on a floor that is not slippery.", "Step your feet further back, on a floor that is not slippery."),
  ready=("Stand at arm's length from a wall, hands flat at chest height.", "Stand at arm's length from a wall. Put your hands flat on it at chest height.")),
 "row": dict(name="Backpack row",
  hook="No weights at home? Put a few books in a backpack.",
  how=[("Put a chair against a wall so it cannot move. Rest one hand on the seat, with a flat back.", "Put a chair against a wall so it cannot move. Put a few books in a backpack."),
       ("Pull the backpack up to your ribs, elbow close. Lower it slowly. Then change sides.", "Pull it up to your ribs, keeping your elbow close. Lower it slowly.")],
  easier=("Too hard? Take books out, or use a water bottle.", "Take books out, or use a water bottle."),
  harder=("Too easy? Add a book.", "Add a book."),
  ready=("Chair against a wall. One hand on the seat, back flat. Backpack in the other hand.", "Lean forward with a flat back and rest one hand on the seat. Hold the backpack in the other hand.")),
 "bridge": dict(name="Hip bridge",
  hook="A strength move you do lying down.",
  how=[("Lie on your back, knees bent, feet flat, hip-width apart.", "Lie on your back with your knees bent and your feet flat, hip-width apart."),
       ("Press through your heels and lift your hips. Lower slowly. Do not arch your back to get higher.", "Lower slowly. Do not arch your back to get higher.")],
  easier=("Too hard? Lift only as high as is comfortable. Cannot get up from the floor by yourself? Use a firm bed, or skip it.", "Lift only as high as is comfortable. If you cannot get up from the floor by yourself, do it on a firm bed or skip it."),
  harder=("Too easy? Hold the top for three seconds.", "Hold the top for three seconds."),
  ready=("Lie on your back, knees bent, feet flat.", "Lie on your back with your knees bent and your feet flat, hip-width apart.")),
 "heel": dict(name="Heel raise",
  hook="A small move for your calves. Do it behind a chair.",
  how=[("Stand behind a solid chair and hold its back with both hands.", "Stand behind a solid chair and hold its back with both hands."),
       ("Lift both heels as far as is comfortable. Lower them slowly.", "Lift both heels as far as is comfortable.")],
  easier=("Too hard? Lift your heels only a little.", "Lift your heels only a little."),
  harder=("Too easy? Hold the top for three seconds. Keep holding the chair.", "Hold the top for three seconds. Keep holding the chair."),
  ready=("Stand behind a solid chair and hold its back with both hands.", "Stand behind a solid chair and hold its back with both hands.")),
}
KINDS = ("with-me", "how-to", "easier-harder")
TITLE = {"with-me": "{n}: do eight with me", "how-to": "{n}: how to do it at home", "easier-harder": "{n}: make it easier or harder"}
# Follow-alongs first for the two moves that need no kit, then one of each kind a week.
ORDER = [(m, KINDS[(i + j) % 3]) for j in range(3) for i, m in enumerate(M)]


def episode(move, kind):
    d, facts, sc = M[move], [], []
    def say(text, quote=None, hold=0.25):
        sc.append({"narration": text, "hold": hold, "cues": []})
        if quote: facts.append((text.rstrip("."), quote))
    reps = None
    if kind == "how-to":
        say(d["hook"])
        for t, q in d["how"]: say(t, q)
        say(RESERVE[0], RESERVE[1])
    elif kind == "easier-harder":
        say(d["name"] + ". Change one thing until it fits you.")
        say(*d["easier"]); say(*d["harder"]); say(RESERVE[0], RESERVE[1])
    else:
        side = " on one side" if move == "row" else ""
        say(f"{d['name']}. Do eight with me{side}.", EIGHT)
        say(ASK)  # before the set, never after it
        say(*d["ready"])
        say("Go slowly. Breathe the whole time. Stop if anything hurts.", None)
        reps = {"scene": 3, "count": 8, "sec": 3.5}
        sc[3]["hold"] = 8 * 3.5 + 0.8
        if move == "row": say("Now change sides, and do the same again.", "Do all the repetitions, then change sides.")
    if kind != "with-me": say(ASK)
    say(END, None, 0)
    return sc, facts, reps


def main():
    ap = argparse.ArgumentParser(); a = ap.add_argument
    a("--list", action="store_true"); a("--slug"); a("--date"); a("--out"); a("--guides-url", default="https://liftwhileyoulose.com/guides/"); a("--start-url", default=URL); a("--check")
    o = ap.parse_args()
    eps = {f"move-{m}-{k}": (m, k) for m, k in ORDER}
    if o.check:
        page = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", open(o.check).read())))
        miss = sorted({q for m, k in ORDER for _, q in episode(m, k)[1] if q not in page})
        print("quotes missing from the page:", miss or "none"); return 1 if miss else 0
    if o.list:
        for s, (m, k) in eps.items(): print(s, "|", TITLE[k].format(n=M[m]["name"]), "|", sum(len(x["narration"]) for x in episode(m, k)[0]))
        return 0
    m, k = eps[o.slug]; sc, facts, reps = episode(m, k); title = TITLE[k].format(n=M[m]["name"])
    sb = {"id": f"lwyl-{o.slug}-{o.date}", "voice": "en-AU-NatashaNeural", "rate": "-4%", "plain": True, "slug": o.slug, "kind": "lwyl-short", "title": title,
          "description": f"Education, not medical advice. The voice is AI-generated.\nThe full free session, with who should ask a clinician first: {o.start_url}\nTrackers and guides: {o.guides_url}\n#glp1 #strengthtraining",
          "meta": {"headline": "Lift While You Lose", "disclosure": "Education, not medical advice.", "move": m, "title": M[m]["name"], "cards": []},
          "scenes": sc, "facts": [{"type": "sourced", "spoken": s, "url": URL, "fetched": o.date, "quote": q} for s, q in facts]}
    if reps: sb["meta"]["reps"] = reps
    json.dump(sb, open(o.out, "w"), indent=1, ensure_ascii=False); print("wrote", o.out); return 0


if __name__ == "__main__":
    sys.exit(main())
