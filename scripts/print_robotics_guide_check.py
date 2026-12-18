#!/usr/bin/env python3
"""Weekly re-check of the 3D printing parts for home robots guide (shortcut for living_guide_check.py).

Usage: python3 scripts/print_robotics_guide_check.py [--json out.json] [--no-links] [--strict]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from living_guide_check import ROOT, main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(ROOT / "scripts" / "data" / "print_robotics_guide_sources.json"))
