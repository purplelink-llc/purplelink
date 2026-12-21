# three.js 0.187.0 (MIT)

`three-board-0.187.0.min.js` is a tree-shaken, minified ES module build of three.js 0.187.0 holding only the classes
the 3D chess board uses (see `entry.js`). Licence: `LICENSE.txt` (MIT).

Source: https://github.com/mrdoob/three.js/tree/r187 and the npm package `three@0.187.0`.

Rebuild:

    npm install three@0.187.0 esbuild@0.25
    npx esbuild entry.js --bundle --format=esm --minify --legal-comments=none --outfile=three-board-0.187.0.min.js

Loaded only by `site/games/chess/board3d.js`, and only when a player picks the 3D view.
