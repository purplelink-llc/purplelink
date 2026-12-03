# Stockfish in the browser

The files in this folder are Stockfish.js 19 (npm package `stockfish`, version 19.0.1), the "lite single-threaded"
build: Stockfish 19 compiled to WebAssembly with a small neural network.

- `stockfish-19-lite-single.js` and `stockfish-19-lite-single.wasm` are copied unchanged from the npm package
  (`bin/` in the tarball). SHA-256:
  - js: `ccb130d7ff29408531c47d859a49f91d59d4f482d05a53eb1a3231a4f624c91a`
  - wasm: `ee4f115bdb2d32cadf96cada104a05b5ec257d7ad6f57582190b49bc71f096de`
- Licence: GNU General Public License version 3. The full text is in `COPYING.txt` next to this file.
- Corresponding source:
  - Stockfish.js, the WebAssembly port and build scripts: https://github.com/nmrugg/stockfish.js (tag for 19.0.1)
  - Stockfish itself: https://github.com/official-stockfish/Stockfish
  - The packaged tarball: https://registry.npmjs.org/stockfish/-/stockfish-19.0.1.tgz
- Authors: Stockfish by T. Romstad, M. Costalba, J. Kiiski, G. Linscott and other contributors; the JavaScript and
  WebAssembly port by Nathan Rugg and Chess.com, LLC.

Stockfish runs as a separate program in a Web Worker. The Purplelink pages talk to it only through the UCI text
protocol (`site/games/chess/engine.js`), and that page code is not part of Stockfish.

You may copy, change and share Stockfish under the terms of the GPL version 3. If you want the source and cannot
reach the links above, write to ben@purplelink.llc and we will send it.
