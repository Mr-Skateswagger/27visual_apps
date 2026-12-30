// Run with: node --test rink-motion-capture/tests/
import test from "node:test"; import assert from "node:assert/strict";
import { KEYS, solve, cut, at, mirror, findLoop, pack, unpack, toModule, fileName, DEFAULTS } from "../solve.js";

/* A made-up person, in the tracker's own terms: metres, y down, z away from the camera. They sway and march in place, two marches a second. */
const person = (t, lost = false) => {
  if (lost) return null; const w = Array.from({ length: 33 }, () => [0, -.6, 0, 1]), a = Math.sin(t * Math.PI * 4), sway = .06 * a, set = (i, x, y, z) => { w[i] = [x, y, z, 1]; };
  set(0, sway, -.62, -.12); set(7, .07 + sway, -.62, 0); set(8, -.07 + sway, -.62, 0); set(11, .18 + sway, -.46, 0); set(12, -.18 + sway, -.46, 0); set(23, .1, 0, 0); set(24, -.1, 0, 0);
  for (const [s, o] of [[1, 0], [-1, 1]]) { const up = Math.max(0, a * s) * .2; set(13 + o, s * .3 + sway, -.2, 0); set(15 + o, s * .34 + sway, .02, -.1); for (const k of [17, 19, 21]) set(k + o, s * .35 + sway, .1, -.12); set(25 + o, s * .1, .4 - up * .6, -.02 - up); set(27 + o, s * .1, .8 - up, .02); set(29 + o, s * .1, .85 - up, .06); set(31 + o, s * .12, .86 - up, -.14); }
  return { w, n: w.map(p => [.5 + p[0] * .3, .5 + p[1] * .5]) };
};
const clip = (n = 90, gaps = []) => Array.from({ length: n }, (_, i) => person(i / 30, gaps.includes(i))), solved = (o = {}, g) => solve(clip(90, g), 30, { ...DEFAULTS, ...o });
const sane = m => m.poses.every(p => KEYS.every(k => Number.isFinite(p[k])));

test("every number of every pose is filled in", () => { const m = solved(); assert.equal(m.poses.length, 90); assert.ok(sane(m)); });
test("lifted feet come up, one after the other", () => { const m = solved(), l = m.poses.map(p => p.FLy), r = m.poses.map(p => p.FRy); assert.ok(Math.max(...l) - Math.min(...l) > .07); assert.ok(Math.max(...r) - Math.min(...r) > .07); const i = l.indexOf(Math.max(...l.slice(10, 80))); assert.ok(l[i] > r[i]); });
test("frames with nobody in them are filled in and counted", () => { const m = solved({}, [20, 21, 22, 50]); assert.ok(sane(m)); assert.equal(m.seen.filter(s => !s).length, 4); });
test("a clip with nobody in it gives nothing", () => assert.equal(solve(Array(30).fill(null), 30, DEFAULTS), null));
test("mirroring twice changes nothing", () => { const p = solved().poses[12], q = mirror(mirror(p)); for (const k of KEYS) assert.ok(Math.abs(p[k] - q[k]) < 1e-9, k); });
test("a loop ends where it starts", () => { const c = cut(solved(), 5, 50, true), a = at(c, 0), b = at(c, c.seconds); for (const k of KEYS) assert.ok(Math.abs(a.pose[k] - b.pose[k]) < .02, k); });
test("it finds the length of a repeating move", () => { const l = findLoop(solved(), 1, 2), beats = (l.b - l.a) / 15; assert.ok(Math.abs(beats - Math.round(beats)) < .15, String(l.b - l.a)); });
test("a motion file opens as it was saved", () => { const c = cut(solved(), 5, 50, false), d = unpack(JSON.parse(JSON.stringify(pack(c, "Test", 4)))); assert.ok(Math.abs(c.seconds - d.seconds) < 1e-6); for (const t of [0, .4, 1.1]) for (const k of KEYS) assert.ok(Math.abs(at(c, t).pose[k] - at(d, t).pose[k]) < .002, k); });
test("a file that isn't a motion is refused", () => { for (const bad of [null, {}, { frames: [] }, { fps: 30, frames: [["x"]] }]) assert.throws(() => unpack(bad)); });
test("the game file runs on its own and gives the same poses", async () => {
  const c = cut(solved(), 5, 50, true), code = toModule(c, 'He said "Go" */ now', 8), m = await import("data:text/javascript," + encodeURIComponent(code)), pose = m.pose(.5), want = at(c, c.seconds / 2).pose; for (const k of KEYS) assert.ok(Math.abs(pose[k] - want[k]) < .01, `${k} ${pose[k]} ${want[k]}`);
});
test("file names are safe", () => assert.match(fileName("Corner / Pocket ☆ 2"), /^[a-z0-9-]+$/i));
