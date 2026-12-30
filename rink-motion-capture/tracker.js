// Finds a body in a clip, one frame at a time, and follows the same skater all the way through.
// The tracker is Google's MediaPipe Pose. It runs right here on the computer, and the clip is never sent anywhere.
const from = p => new URL(p, document.baseURI).href, FPS = 30, BIG = 1024;
let ready = null;
async function bytes(url, step) {
  const r = await fetch(url); if (!r.ok) throw Error("The body tracker couldn't load (" + r.status + ")."); const total = +r.headers.get("content-length") || 31e6, parts = []; let got = 0;
  if (!r.body) return new Uint8Array(await r.arrayBuffer()); const read = r.body.getReader(); for (;;) { const { done, value } = await read.read(); if (done) break; parts.push(value); got += value.length; step(Math.min(.99, got / total)); }
  const all = new Uint8Array(got); let at = 0; for (const p of parts) { all.set(p, at); at += p.length; } return all;
}
export function load(step = () => {}) {
  return ready ||= (async () => {
    const { PoseLandmarker } = await import("./tracker/vision.js"), files = { wasmLoaderPath: from("tracker/vision_wasm_internal.js"), wasmBinaryPath: from("tracker/vision_wasm_internal.wasm") }, model = await bytes("tracker/pose-best.bin", step);
    const make = delegate => PoseLandmarker.createFromOptions(files, { baseOptions: { modelAssetBuffer: model.slice(), delegate }, runningMode: "IMAGE", numPoses: 4, minPoseDetectionConfidence: .4, minPosePresenceConfidence: .4 });
    if (new URLSearchParams(location.search).has("cpu")) return make("CPU"); try { return await make("GPU"); } catch (e) { console.warn("No graphics tracker, using the processor", e); return make("CPU"); }
  })().catch(e => { ready = null; throw e; });
}

const seek = (video, t) => new Promise((ok, no) => {
  if (Math.abs(video.currentTime - t) < 1e-4 && video.readyState >= 2) return ok(); const end = f => v => { clearTimeout(late); video.removeEventListener("seeked", good); video.removeEventListener("error", bad); f(v); }, good = end(ok), bad = end(() => no(Error("The clip stopped playing partway."))), late = setTimeout(good, 4000);
  video.addEventListener("seeked", good); video.addEventListener("error", bad); video.currentTime = t;
});
/* Every point counts, even faint ones. Leaving faint feet out would crop them off, and then they'd never be found again. */
const boxOf = n => { const xs = n.map(p => p.x), ys = n.map(p => p.y); return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) }; };

/* Look for people in one part of the picture. The answer is in fractions of the whole picture. */
const sheet = document.createElement("canvas"), pen = sheet.getContext("2d", { willReadFrequently: false });
function look(tool, video, c) {
  const W = video.videoWidth, H = video.videoHeight, sw = (c.x1 - c.x0) * W, sh = (c.y1 - c.y0) * H, k = Math.min(BIG / Math.max(sw, sh), Math.max(1, 512 / Math.max(sw, sh))); sheet.width = Math.max(32, Math.round(sw * k)); sheet.height = Math.max(32, Math.round(sh * k));
  pen.drawImage(video, c.x0 * W, c.y0 * H, sw, sh, 0, 0, sheet.width, sheet.height); const r = tool.detect(sheet);
  return r.landmarks.map((l, i) => { const n = l.map(p => ({ x: c.x0 + p.x * (c.x1 - c.x0), y: c.y0 + p.y * (c.y1 - c.y0), visibility: p.visibility })), b = boxOf(n); return { n, w: r.worldLandmarks[i], b, cx: (b.x0 + b.x1) / 2, cy: (b.y0 + b.y1) / 2, h: b.y1 - b.y0 }; });
}
const ALL = { x0: 0, x1: 1, y0: 0, y1: 1 };

/* Track from one time to another. `tap` is where the person clicked: { x, y, t }, or null for whoever is biggest. */
export async function capture(video, { start, end, tap, step, stopped }) {
  const tool = await load(), count = Math.max(4, Math.floor((end - start) * FPS) + 1), aspect = video.videoWidth / video.videoHeight, frames = Array(count).fill(null), dist = (a, b) => Math.hypot((a.cx - b.cx) * aspect, a.cy - b.cy);
  const first = tap ? Math.max(0, Math.min(count - 1, Math.round((tap.t - start) * FPS))) : 0; let done = 0;
  async function run(i0, dir, was) {
    let speed = { x: 0, y: 0 }, lost = 0;
    for (let i = i0; i >= 0 && i < count; i += dir) {
      if (stopped()) return was; await seek(video, Math.min(start + i / FPS, Math.max(0, video.duration - .001))); let hit = null;
      if (was) {
        const px = was.cx + speed.x, py = was.cy + speed.y, pad = Math.max(.12, was.h * .75) * (1 + lost * .25), c = { x0: Math.max(0, px - pad * 1.15 / aspect), x1: Math.min(1, px + pad * 1.15 / aspect), y0: Math.max(0, py - pad), y1: Math.min(1, py + pad) }, near = { cx: px, cy: py }, best = l => l.filter(p => dist(p, near) < was.h * (.4 + lost * .1) && p.h > was.h * .45 && p.h < was.h * 2).sort((a, b) => dist(a, near) - dist(b, near))[0];
        if (c.x1 - c.x0 > .02 && c.y1 - c.y0 > .02) hit = best(look(tool, video, c)); if (!hit) hit = best(look(tool, video, ALL));
      } else { const l = look(tool, video, ALL); hit = tap && i === first ? l.sort((a, b) => dist(a, { cx: tap.x, cy: tap.y }) - dist(b, { cx: tap.x, cy: tap.y }))[0] : l.sort((a, b) => b.h - a.h)[0]; }
      if (hit) { if (was) speed = { x: (hit.cx - was.cx) * .5 * !lost, y: (hit.cy - was.cy) * .5 * !lost }; was = hit; lost = 0; frames[i] = { w: hit.w.map((p, k) => [p.x, p.y, p.z, hit.n[k].visibility ?? 1]), n: hit.n.map(p => [p.x, p.y]) }; } else if (was) { speed = { x: 0, y: 0 }; if (++lost > FPS) was = null; }
      step(++done / count, frames[i], i); await new Promise(r => setTimeout(r));
    } return was;
  }
  await run(first, 1, null); if (first > 0 && !stopped()) { const f = frames[first]; let seed = null; if (f) { const n = f.n.map(([x, y], k) => ({ x, y, visibility: f.w[k][3] })), b = boxOf(n); seed = { b, cx: (b.x0 + b.x1) / 2, cy: (b.y0 + b.y1) / 2, h: b.y1 - b.y0 }; } await run(first - 1, -1, seed); }
  return stopped() ? null : { fps: FPS, start, frames, aspect };
}
