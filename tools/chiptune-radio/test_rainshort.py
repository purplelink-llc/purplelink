"""The rainy-forest Short: its window and its timeline. rainshort repoints the effects at a tall grid when imported, so it is looked at from a
process of its own."""
import json
import subprocess
import sys
from pathlib import Path

import rainpose

HERE = Path(__file__).resolve().parent
PROBE = """
import json, rainshort as s
states = [s.state(n) for n in range(int(s.SECONDS * 15))]
def first(test):
    return next(n for n, st in enumerate(states) if test(*st)) / 15
print(json.dumps(dict(size=[s.W * s.SCALE, s.H * s.SCALE], comp=s.comp(),
                      hat=first(lambda who, fox, sparks: bool(who) and who["hat"] > 5),
                      sparks=first(lambda who, fox, sparks: sparks >= 0),
                      wake=first(lambda who, fox, sparks: bool(fox) and fox["lift"] > 0.5),
                      still_moving_at_end=any(states[-1][:2]),
                      lute=s.rainpose.WHO["lute"][0])))
"""


def test_the_short_is_vertical_and_shows_the_hat_tip_first():
    out = json.loads(subprocess.run([sys.executable, "-c", PROBE], cwd=HERE, check=True, capture_output=True, text=True).stdout)
    assert out["size"] == [1080, 1920]
    assert out["hat"] < 4                                    # the hat tip is in the first seconds
    assert 15 < out["sparks"] < 18 and 17 < out["wake"] < 25
    assert not out["still_moving_at_end"]                    # everyone is at rest where the loop joins
    cols = rainpose.VERT["cols"]
    assert 0 < out["comp"]["fire"][0] < cols and out["lute"] - rainpose.VERT["left"] < cols
    assert rainpose.WHO["lute"][0] == 303.0                  # the wide picture keeps its lute where it was
