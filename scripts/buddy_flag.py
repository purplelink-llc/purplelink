#!/usr/bin/env python3
"""Turn Buddy, the site chat, on or off at once, with no deploy (docs/designs/buddy-chat.md, section 1).

  python3 scripts/buddy_flag.py off      # chat and free checks answer "Buddy is taking a nap and will be back tomorrow"
  python3 scripts/buddy_flag.py on
  python3 scripts/buddy_flag.py status   # flags plus today's and this month's chat spend
  python3 scripts/buddy_flag.py coupon on|off   # the 20% code (docs/designs/buddy-coupon.md); off by default, and
                                                # on only after backend/setup_buddy_coupon.py made the coupon

Needs the Modal CLI login (uvx --from modal ...). Writes the "flag:" keys in the buddy-chat Dict and their durable copy on
the volume, since a Dict entry expires after 7 days without use.
"""
import sys
import time
from pathlib import Path

import modal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from latextools.durable_dict import DurableDict  # noqa: E402


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    d = modal.Dict.from_name("buddy-chat", create_if_missing=True)
    flags = DurableDict(d, modal.Volume.from_name("paper-review-durable"), "buddy-flags", key_prefix="flag:")
    if cmd in ("on", "off"):
        flags["flag:enabled"] = cmd == "on"
    elif cmd == "coupon" and len(sys.argv) > 2 and sys.argv[2] in ("on", "off"):
        flags["flag:coupon"] = sys.argv[2] == "on"
    elif cmd != "status":
        print(__doc__)
        return 2
    t = time.gmtime()
    day = d.get(f"spend:day:{time.strftime('%Y-%m-%d', t)}", 0.0)
    month = d.get(f"spend:month:{time.strftime('%Y-%m', t)}", 0.0)
    print(f"enabled={flags.get('flag:enabled', True) is not False}  coupon={flags.get('flag:coupon', False) is True}  "
          f"spend today=${day:.4f}  this month=${month:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
