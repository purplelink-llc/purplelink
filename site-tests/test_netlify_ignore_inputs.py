"""Every script the Netlify build command runs must be a build input in scripts/netlify_ignore.sh.

Otherwise a commit that changes only that script reads as "no build-input change" and its effect never ships.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_build_command_scripts_are_ignore_inputs():
    toml = (ROOT / "netlify.toml").read_text(encoding="utf-8")
    command = re.search(r'^\s*command\s*=\s*"(.*)"\s*$', toml, re.M).group(1)
    scripts = set(re.findall(r"python3 (scripts/[\w./-]+\.py)", command))
    assert scripts, "no python scripts found in the netlify build command"
    sh = (ROOT / "scripts" / "netlify_ignore.sh").read_text(encoding="utf-8")
    inputs_block = re.search(r"INPUTS=\((.*?)\)", sh, re.S).group(1)
    inputs = inputs_block.split()
    missing = sorted(s for s in scripts if not any(s == i or s.startswith(i.rstrip("/") + "/") for i in inputs))
    assert not missing, f"add to INPUTS in scripts/netlify_ignore.sh: {missing}"
