# Rink Rush motion capture

Copies the motion from a video clip onto the Rink Rush skaters. It tracks the body in the clip, turns it into the pose numbers the game's skaters run on, shows it on the real Guy or Girl, and saves the move as a file the game can load. Everything runs on your computer. The clip is never uploaded.

## What's here

| File | What it does |
|---|---|
| `index.html`, `app.css`, `app.js` | The app: clip, skater, timeline and controls |
| `tracker.js` | Finds and follows one skater through the clip |
| `solve.js` | Turns tracked points into skater poses, cuts loops, reads and writes move files |
| `stage.js` | Shows the skater in the game's rink |
| `tests/` | `node --test tests/*.mjs` |

This repository is public, so the game's own files are **not** in it. To run the app from here, put these beside `index.html` (they're ignored by git):

- From Rink Rush version 3: `skater.js moves.js rest.js looks.js rink.js toon.js drape.js face.js paint.js show.js`, `logo.webp`, the `back*` and `print*` pictures, and `parts/`
- In `tracker/`: `vision.js` (`vision_bundle.mjs`), `vision_wasm_internal.js` and `.wasm` from the npm package `@mediapipe/tasks-vision`, and Google's heavy pose landmarker model as `pose-best.bin`. The published app's copy of `vision.js` has the library's usage log switched off.

Then serve the folder, for example with `python3 -m http.server`.

## Putting a move in the game

**Download for the game** gives a small file with no dependencies (inside Claude it saves as `.js.txt`, so take `.txt` off the name):

```js
import * as cornerPocket from "./corner-pocket.js";
cornerPocket.pose(p);   // the skater's pose, p from 0 (start) to 1 (end)
cornerPocket.turn(p);   // which way they face, in radians
cornerPocket.travel(p); // how far they've rolled sideways, in metres
```

## Limits

One camera can't measure depth well, so reaching or stepping straight at the camera is the roughest. Splits and big leg swings are the least exact. Jumps stay on the floor, and fingers aren't tracked.
