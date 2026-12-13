#!/bin/bash
# Compile each failing case with TinyTeX's pdflatex and keep the real log next to the source.
# Work happens in a temp folder, so only the .log files are written into this folder.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
tex="${TEX_BIN:-$HOME/Library/TinyTeX/bin/universal-darwin}"
[ -x "$tex/pdflatex" ] || { echo "pdflatex not found in $tex (set TEX_BIN)"; exit 1; }
work="$(mktemp -d)"
[ -d "$work" ] || exit 1
for src in "$here"/c0*.tex; do
  name="$(basename "$src" .tex)"
  cp "$src" "$work/$name.tex"
  ( cd "$work" && "$tex/pdflatex" -interaction=nonstopmode "$name.tex" >/dev/null 2>&1 )
  cp "$work/$name.log" "$here/$name.log"
  echo "== $name"
  grep -n -m1 -A4 '^!' "$here/$name.log" || echo "(no error line)"
done
rm -r "${work:?}"
