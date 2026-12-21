#!/usr/bin/env python3
"""Weekly re-check of the 3D printing and AI models guide (shortcut for living_guide_check.py).

Usage: python3 scripts/printing_guide_check.py [--json out.json] [--no-links] [--strict]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from living_guide_check import ROOT, main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(ROOT / "scripts" / "data" / "printing_guide_sources.json"))
