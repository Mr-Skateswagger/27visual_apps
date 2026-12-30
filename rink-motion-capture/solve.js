// Turns tracked body points into Rink Rush poses. No drawing and no browser in here, so it can be tested alone.
//
// In:  frames, evenly spaced: { w: 33 x [x, y, z, seen], n: 33 x [x, y] } or null where nobody was found.
//      `w` is MediaPipe's world landmarks (metres, y down, z away from the camera), `n` is the same points on the picture (0 to 1).
// Out: the same pose numbers the game's moves.js uses (metres and radians, +x the skater's left, +z forward).
export const KEYS = ["FLx", "FLy", "FLz", "FLw", "FLp", "FRx", "FRy", "FRz", "FRw", "FRp", "Px", "Py", "Pz", "Pw", "Pr", "Pp", "Cw", "Cr", "Cp", "Hw", "Hp", "ALs", "ALa", "ALe", "ALi", "ARs", "ARa", "ARe", "ARi", "ALh", "ARh", "SLu", "SLf", "SRu", "SRf"];
export const DEFAULTS = { smooth: .35, energy: 1, tilt: 0, mirror: false, turns: true, travel: false };
const TAU = Math.PI * 2, LEG = .6714, PROUD = .075, CLEAR = .1; // the skater's leg length, and how their chest and arms sit at zero
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t;
const ease = (a, b, v) => { v = clamp((v - a) / (b - a), 0, 1); return v * v * (3 - 2 * v); };
const wrap = a => a - TAU * Math.round(a / TAU), near = (a, was) => was + wrap(a - was);
const median = l => { if (!l.length) return 0; const s = [...l].sort((a, b) => a - b); return s[s.length >> 1]; };
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2], len = a => Math.hypot(...a), unit = a => { const l = len(a) || 1; return a.map(v => v / l); };
const spin = (v, a) => { const c = Math.cos(a), s = Math.sin(a); return [c * v[0] + s * v[2], v[1], c * v[2] - s * v[0]]; }; // round the upright axis

/* 3x3 rotations, in the same order the skater is built with (yaw, then pitch, then roll). */
const mul = (a, b) => { const o = []; for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) o.push(a[r * 3] * b[c] + a[r * 3 + 1] * b[c + 3] + a[r * 3 + 2] * b[c + 6]); return o; };
const RX = a => [1, 0, 0, 0, Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a)], RY = a => [Math.cos(a), 0, Math.sin(a), 0, 1, 0, -Math.sin(a), 0, Math.cos(a)], RZ = a => [Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a), 0, 0, 0, 1];
const YXZ = (x, y, z) => mul(RY(y), mul(RX(x), RZ(z)));
const back = (m, v) => [m[0] * v[0] + m[3] * v[1] + m[6] * v[2], m[1] * v[0] + m[4] * v[1] + m[7] * v[2], m[2] * v[0] + m[5] * v[1] + m[8] * v[2]]; // out of the world, into m

/* Smooth both ways in time, so nothing arrives late. Points the camera could not see lean on their neighbours. */
export function blur(list, sigma, weight) {
  if (sigma < .2) return [...list]; const r = Math.ceil(sigma * 3), k = Array.from({ length: r + 1 }, (_, i) => Math.exp(-i * i / (2 * sigma * sigma)));
  return list.map((_, i) => { let s = 0, n = 0; for (let j = Math.max(0, i - r); j <= Math.min(list.length - 1, i + r); j++) { const w = k[Math.abs(i - j)] * (weight ? weight[j] : 1); s += list[j] * w; n += w; } return n ? s / n : list[i]; });
}

const NOSE = 0, EARS = [7, 8], SHO = [11, 12], ELB = [13, 14], WRI = [15, 16], HIP = [23, 24], KNE = [25, 26], ANK = [27, 28], HEEL = [29, 30], TOE = [31, 32];
const USED = [NOSE, ...EARS, ...SHO, ...ELB, ...WRI, ...HIP, ...KNE, ...ANK, ...HEEL, ...TOE], PAIRS = [EARS, SHO, ELB, WRI, HIP, KNE, ANK, HEEL, TOE];

/* The tracker sometimes swaps left and right for a few frames when a skater turns their back. If swapping makes a
   frame follow on much better from the one before, it was a swap. */
function unswap(P) {
  let was = null;
  for (const f of P) { if (!f) continue; if (was) { let a = 0, b = 0; for (const [l, r] of PAIRS.slice(1)) { a += len(sub(f[l], was[l])) + len(sub(f[r], was[r])); b += len(sub(f[r], was[l])) + len(sub(f[l], was[r])); } if (b < a * .55) for (const [l, r] of PAIRS) [f[l], f[r]] = [f[r], f[l]]; } was = f; }
}

/* A phone held at an angle makes the floor look tipped. While both skates are down the line between them should be
   level, so the slope that best levels every frame is the floor. `tilt` adds the person's own correction. */
const legOf = P => { const l = P.flatMap(f => [0, 1].map(i => len(sub(f[HIP[i]], f[KNE[i]])) + len(sub(f[KNE[i]], f[ANK[i]])))).sort((a, b) => a - b); return l[Math.floor(l.length * .7)] || .8; };
function level(P) {
  // Start from balance: while someone stands tall, their weight sits over the skate that carries them, a little ahead
  // of the ankle. Deep and stretched-out poses say nothing about the camera, and neither does a small lean.
  const leg = legOf(P), leans = [];
  P.forEach(f => {
    const w = [0, 1].map(i => Math.exp(-(f[ANK[i]][1] - Math.min(f[ANK[0]][1], f[ANK[1]][1])) / .05)), feet = f[ANK[0]].slice(0, 3).map((c, i) => (c * w[0] + f[ANK[1]][i] * w[1]) / (w[0] + w[1])), hips = mid(f[HIP[0]], f[HIP[1]]), v = sub(mid(hips, mid(f[SHO[0]], f[SHO[1]])), feet);
    if (len(sub(hips, feet)) < leg * .88 || len(sub(f[ANK[0]], f[ANK[1]])) > .45 * leg) return; const t = unit(sub(mid(f[TOE[0]], f[TOE[1]]), mid(f[HEEL[0]], f[HEEL[1]])).map((c, i) => i === 1 ? 0 : c)); leans.push([Math.atan2(v[0], v[1]) - t[0] * .05, Math.atan2(v[2], v[1]) - t[2] * .05]);
  });
  const guess = c => { const m = leans.length < P.length * .2 ? 0 : median(leans.map(l => l[c])); return -Math.tan(Math.sign(m) * clamp(Math.abs(m) - .04, 0, c ? .4 : .25)); }, bx = guess(0), bz = guess(1), hold = .025 * P.length;
  let xx = hold, zz = hold, xz = 0, xy = hold * bx, zy = hold * bz;
  for (const f of P) { const low = i => Math.min(f[HEEL[i]][1], f[TOE[i]][1]), d = sub(f[ANK[0]], f[ANK[1]]), dy = low(0) - low(1), run = Math.hypot(d[0], d[2]); if (run < .12) continue; const slope = Math.abs(dy - bx * d[0] - bz * d[2]) / run, w = slope > .4 ? 0 : 1 / (1 + (slope / .12) ** 2); xx += w * d[0] * d[0]; zz += w * d[2] * d[2]; xz += w * d[0] * d[2]; xy += w * d[0] * dy; zy += w * d[2] * dy; }
  const det = xx * zz - xz * xz || 1; return [clamp((xy * zz - zy * xz) / det, -.25, .25), clamp((zy * xx - xy * xz) / det, -.4, .4)];
}

/* The game's hip height is bent a little near standing (see Skater.update). This undoes it. */
const heightOf = Py => .91 * (1 + Py * lerp(.62, 1, ease(.08, .45, -Py)));
const PyFor = h => { let a = -.95, b = .06; for (let i = 0; i < 24; i++) { const m = (a + b) / 2; if (heightOf(m) < h) a = m; else b = m; } return (a + b) / 2; };

export function solve(frames, fps, options = {}) {
  const o = { ...DEFAULTS, ...options }, seen = frames.map(f => f ? 1 : 0), N = frames.length; if (seen.reduce((a, b) => a + b, 0) < 3) return null;
  let P = frames.map(f => f && f.w.map(p => [p[0], -p[1], -p[2], p[3] ?? 1])); unswap(P);
  // Fill the frames where nobody was found from the ones either side.
  for (let i = 0; i < N; i++) if (!P[i]) { let a = i - 1, b = i + 1; while (b < N && !P[b]) b++; const A = P[a], B = P[b]; P[i] = (A || B).map((p, k) => A && B ? p.map((v, c) => c === 3 ? .05 : lerp(v, B[k][c], 1 / (b - a))) : [p[0], p[1], p[2], .05]); }
  // One-frame spikes go first, then the smoothing.
  const sigma = (.012 + o.smooth * .11) * fps;
  { const next = P.map(f => f.map(p => [...p])); for (const k of USED) { const w = P.map(f => .03 + f[k][3] ** 2); for (let c = 0; c < 3; c++) { const raw = P.map(f => f[k][c]), clean = raw.map((v, i) => i && i < N - 1 ? median([raw[i - 1], v, raw[i + 1]]) : v), s = blur(clean, sigma * (k >= 27 ? 1.15 : 1), w); for (let i = 0; i < N; i++) next[i][k][c] = s[i]; } } P = next; }
  { const [sx, sz] = level(P), rx = Math.atan(sz) + o.tilt, rz = -Math.atan(sx), m = mul(RX(rx), RZ(rz)); // turn everything so that floor is flat
    for (const f of P) for (const k of USED) { const [x, y, z] = f[k]; f[k] = [m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z, f[k][3]]; } }

  // Everyone is scaled to the skater's legs, measured where the legs look longest: a leg pointing at the camera looks short.
  const k = LEG / legOf(P);
  const yaw = (pair, f, was) => { const d = sub(f[pair[0]], f[pair[1]]), a = Math.atan2(-d[2], d[0]); return was === undefined ? a : near(a, was); };
  let hy = [], sy = []; for (const f of P) { hy.push(yaw(HIP, f, hy.at(-1))); sy.push(near(yaw(SHO, f), sy.length ? sy.at(-1) : hy.at(-1))); } hy = blur(hy, sigma); sy = blur(sy, sigma);
  { const off = TAU * Math.round(median(sy.map((v, i) => v - hy[i])) / TAU); if (off) sy = sy.map(v => v - off); }
  const face = blur(hy.map((v, i) => v + wrap(sy[i] - v) * .5), .22 * fps); // which way the whole skater points; the hips and chest twist on top of it

  // Where the skates sit when they are flat, so a boot's own slope is not read as a heel lift.
  const pitch = P.map(f => [0, 1].map(i => { const d = sub(f[TOE[i]], f[HEEL[i]]); return Math.asin(clamp(d[1] / (len(d) || 1), -1, 1)); })), low = P.map(f => [0, 1].map(i => Math.min(f[HEEL[i]][1], f[TOE[i]][1])));
  const flat = [0, 1].map(i => { const l = pitch.filter((_, t) => low[t][i] - low[t][1 - i] < .03).map(p => p[i]); return clamp(median(l.length ? l : pitch.map(p => p[i])), -.6, .5); });
  const nod = P.map((f, t) => { const d = spin(sub(f[NOSE], mid(f[EARS[0]], f[EARS[1]])), -sy[t]); return Math.asin(clamp(-d[1] / (len(d) || 1), -1, 1)); }), nod0 = median(nod);
  const lifts = [0, 1].map(i => low.map(l => Math.max(0, l[i] - Math.min(l[0], l[1])) * k)), press = lifts.map(l => l.map(v => Math.exp(-v / .05)));
  const local = P.map((f, t) => { const h = mid(f[HIP[0]], f[HIP[1]]); return [0, 1].map(i => spin(sub(f[ANK[i]], h), -face[t]).map(v => v * k)); });
  const mids = [0, 2].map(c => blur(local.map((a, t) => (a[0][c] * (.25 + press[0][t]) + a[1][c] * (.25 + press[1][t])) / (.5 + press[0][t] + press[1][t])), .2 * fps));

  const was = [{}, {}], poses = P.map((f, t) => {
    const p = { ALh: .2, ARh: .2 }, H = sub(f[HIP[0]], f[HIP[1]]), S = spin(sub(f[SHO[0]], f[SHO[1]]), -sy[t]), torso = spin(sub(mid(f[SHO[0]], f[SHO[1]]), mid(f[HIP[0]], f[HIP[1]])), -hy[t]);
    // Hips and chest. The tracker only sees the back as one line, so a lean is shared out: most of it folds at the hips.
    const lean = Math.atan2(torso[0], Math.max(.05, torso[1])), bow = Math.atan2(torso[2], Math.max(.05, torso[1])) + .058;
    p.Pw = clamp(hy[t] - face[t], -.9, .9); p.Pr = clamp(-Math.atan2(H[1], Math.hypot(H[0], H[2])) * .8, -.4, .4); p.Pp = clamp(bow * .7, -.5, 1.2); p.Cp = clamp((bow - p.Pp) / .777, -.35, .8);
    p.Cw = clamp(sy[t] - hy[t], -1.25, 1.25); p.Cr = clamp((lean - p.Pr) / .778, -.6, .6);
    const pq = YXZ(p.Pp, p.Pw, -p.Pr), cq = mul(pq, YXZ(p.Cp - PROUD, p.Cw, -p.Cr)), shrug = Math.atan2(S[1], Math.hypot(S[0], S[2])) + p.Pr + p.Cr; p.SLu = clamp(shrug * .08, -.045, .045); p.SRu = -p.SLu; p.SLf = p.SRf = 0;
    // Head: turn and nod, measured from how it usually sits.
    { const d = back(cq, spin(sub(f[NOSE], mid(f[EARS[0]], f[EARS[1]])), -face[t])); p.Hw = clamp(Math.atan2(d[0], Math.max(.02, d[2])), -1.1, 1.1); p.Hp = clamp((nod[t] - nod0) * .8 - (p.Pp + p.Cp) * .25, -.6, .6); }
    for (const i of [0, 1]) {
      const s = "LR"[i], d = i ? -1 : 1, w = was[i], A = "A" + s, F = "F" + s;
      // Arm: which way the upper arm points out of the chest, then how the elbow folds.
      const u = back(cq, unit(spin(sub(f[ELB[i]], f[SHO[i]]), -face[t]))), v = back(cq, unit(spin(sub(f[WRI[i]], f[ELB[i]]), -face[t])));
      let out = Math.asin(clamp(u[0], -1, 1)), swing = Math.atan2(u[2], -u[1]); if (w.swing !== undefined) { // straight out sideways, "forward" means nothing, so hold what it had
        const other = [Math.PI - out, swing + Math.PI], cost = (a, b) => Math.abs(wrap(a - w.out)) + Math.abs(wrap(b - w.swing)) * .7 + (Math.abs(a) > 1.9 ? 1 : 0); if (cost(...other) < cost(out, swing)) [out, swing] = other; out = wrap(out); swing = near(swing, w.swing); swing = lerp(w.swing, swing, ease(.05, .4, Math.abs(Math.cos(out)))); if (swing > 3.6) swing -= TAU; if (swing < -2.2) swing += TAU; }
      w.out = out; w.swing = swing; const aq = mul(RX(-swing), RZ(out)), e = back(aq, v), bend = Math.acos(clamp(-e[1], -1, 1)); let turn = -d * Math.atan2(e[0], e[2]); if (w.turn !== undefined) turn = near(turn, w.turn); w.turn = turn = lerp(w.turn ?? .3, turn, ease(.12, .5, bend)); if (Math.abs(turn) > Math.PI) w.turn = wrap(turn);
      p[A + "s"] = swing; p[A + "a"] = d * out - CLEAR; p[A + "e"] = clamp(bend, 0, 2.6); p[A + "i"] = clamp(wrap(turn), -1.6, 2.4);
      // Skate: where it is under the hips, how far off the floor, which way it points, heel or toe.
      const a = local[t][i], lift = lifts[i][t], toe = unit(spin(sub(f[TOE[i]], f[HEEL[i]]), -face[t])), tip = pitch[t][i] - flat[i], sure = Math.hypot(toe[0], toe[2]);
      p[F + "x"] = clamp(a[0] - mids[0][t], -.9, .9); p[F + "z"] = clamp(a[2] - mids[1][t], -.9, .9); p[F + "y"] = clamp((lift - .035) * ease(.03, .07, lift) * 1.1, 0, .9);
      let w0 = Math.atan2(toe[0], toe[2]); w0 = p.Pw + clamp(wrap(w0 - p.Pw), -1.4, 1.4); w.w = w.w === undefined ? w0 : lerp(w.w, w0, .35 + .65 * ease(.2, .6, sure)); p[F + "w"] = w.w; p[F + "p"] = clamp(Math.sign(tip) * Math.max(0, Math.abs(tip) - .13), -1.1, .8);
    }
    // Hips over the skates: across, forward, and how low they sit.
    p.Px = clamp(-mids[0][t], -.45, .45); p.Pz = clamp(-mids[1][t] - .06, -.45, .4); const under = [0, 1].map(i => local[t][i][1] - p["F" + "LR"[i] + "y"]); p.Py = PyFor(.2 + .02 - Math.min(...under)); return p;
  });
  const out = {}; for (const key of KEYS) out[key] = blur(poses.map(p => p[key]), sigma * (/^F.[wp]$/.test(key) ? 1.1 : .5));
  const E = o.energy; if (E !== 1) for (const key of KEYS) { if (/^F.y$/.test(key)) { out[key] = out[key].map(v => v * E); continue; } const c = out[key].reduce((a, b) => a + b, 0) / N; out[key] = out[key].map(v => c + (v - c) * E); if (/^A.e$/.test(key)) out[key] = out[key].map(v => Math.max(0, v)); }

  // Rolling across the picture, in the skater's metres. Depth is too rough a guess from one camera to use.
  const x = frames.map(() => 0); if (o.travel) {
    const aspect = o.aspect || 16 / 9, at = [], per = []; let last = 0;
    for (const f of frames) { if (!f) { at.push(last); continue; } let world = 0, seenLen = 0; for (const [a, b] of [[11, 23], [12, 24], [23, 25], [24, 26], [25, 27], [26, 28]]) { world += Math.hypot(f.w[a][0] - f.w[b][0], f.w[a][1] - f.w[b][1]); seenLen += Math.hypot((f.n[a][0] - f.n[b][0]) * aspect, f.n[a][1] - f.n[b][1]); } if (seenLen > .01) per.push(world / seenLen); at.push(last = ((f.n[23][0] + f.n[24][0]) / 2 - .5) * aspect); }
    const m = median(per) * k, s = blur(at, .12 * fps); for (let i = 0; i < N; i++) x[i] = clamp((s[i] - s[0]) * m, -4, 4);
  }
  let turn = o.turns ? face : face.map(() => 0); let list = Array.from({ length: N }, (_, i) => Object.fromEntries(KEYS.map(key => [key, out[key][i]])));
  if (o.mirror) { list = list.map(mirror); turn = turn.map(v => -v); for (let i = 0; i < N; i++) x[i] = -x[i]; }
  { const lap = TAU * Math.round(turn[0] / TAU); turn = turn.map(v => v - lap); }
  return { fps, poses: list, turn, x, seen };
}

export function mirror(p) { const m = {}; for (const key of KEYS) { const from = "FAS".includes(key[0]) ? key[0] + (key[1] === "L" ? "R" : "L") + key.slice(2) : key; m[key] = "xwr".includes(key.at(-1)) ? -p[from] : p[from]; } return m; }
export const mixPose = (a, b, t) => { const o = {}; for (const key of KEYS) o[key] = lerp(a[key], b[key], t); return o; };

/* Cut a piece out. With `loop`, the end is eased into the start so that it can go round and round. */
export function cut(motion, from, to, loop) {
  const { fps } = motion, a = clamp(Math.round(from), 0, motion.poses.length - 2), b = clamp(Math.round(to), a + 1, motion.poses.length - 1), poses = motion.poses.slice(a, b + 1).map(p => ({ ...p })), n = poses.length - 1, t0 = TAU * Math.round(motion.turn[a] / TAU), turn = motion.turn.slice(a, b + 1).map(v => v - t0), x = motion.x.slice(a, b + 1).map(v => v - motion.x[a]);
  let laps = 0; if (loop) {
    laps = Math.round((turn[n] - turn[0]) / TAU); const goal = turn[0] + laps * TAU, gap = goal - turn[n], slip = x[n], join = Math.min(Math.round(fps * .4), n >> 1);
    for (let i = 0; i <= n; i++) { const u = i / n; turn[i] += gap * ease(0, 1, u); x[i] -= slip * ease(0, 1, u); }
    for (let i = n - join; i <= n; i++) { const w = ease(n - join, n, i), was = a - (n - i); poses[i] = mixPose(poses[i], was >= 0 ? motion.poses[was] : poses[0], w); }
  }
  return { fps, poses, turn, x, laps, loop: !!loop, seconds: n / fps };
}
export function at(clip, seconds) { const n = clip.poses.length - 1, f = clamp(seconds * clip.fps, 0, n), i = Math.min(n - 1, Math.floor(f)), t = f - i; return { pose: mixPose(clip.poses[i], clip.poses[i + 1], t), turn: lerp(clip.turn[i], clip.turn[i + 1], t), x: lerp(clip.x[i], clip.x[i + 1], t) }; }

/* The best place to loop: two moments that look alike and move alike, at least `least` seconds apart. */
export function findLoop(motion, least = 1, most = 8) {
  const { fps, poses } = motion, N = poses.length, feel = KEYS.filter(k => !/h$/.test(k)), v = poses.map((p, i) => { const q = poses[Math.min(N - 1, i + 1)], r = poses[Math.max(0, i - 1)]; return [...feel.map(k => p[k]), ...feel.map(k => (q[k] - r[k]) * fps * .06)]; }); let best = null;
  for (let a = 0; a < N; a += 2) for (let b = a + Math.round(least * fps); b < Math.min(N, a + most * fps); b++) { let d = 0; for (let i = 0; i < v[a].length; i++) d += (v[a][i] - v[b][i]) ** 2; const spun = motion.turn[b] - motion.turn[a]; d += Math.min(1, Math.abs(wrap(spun))) ** 2 * 2; let life = 0; for (let i = a; i < b; i += 4) life += Math.abs(v[i][feel.length + 10]) + Math.abs(v[i][feel.length + 21]) + Math.abs(v[i][feel.length]); d = Math.sqrt(d) + .25 / (1 + life); if (!best || d < best.d) best = { a, b, d }; }
  return best;
}

/* ---------- saving ---------- */
const round = v => Math.round(v * 1000) / 1000 || 0;
export const pack = (clip, name, counts) => ({ kind: "rinkrush-motion", v: 1, name, counts, fps: clip.fps, loop: clip.loop, laps: clip.laps, keys: KEYS, frames: clip.poses.map(p => KEYS.map(k => round(p[k]))), turn: clip.turn.map(round), x: clip.x.map(round) });
export function unpack(d) {
  if (d?.kind !== "rinkrush-motion" || !Array.isArray(d.frames) || d.frames.length < 2 || !Array.isArray(d.keys) || !(d.fps > 0)) throw Error("That isn't a Rink Rush motion file.");
  const n = v => { if (!Number.isFinite(v)) throw Error("That motion file is damaged."); return v; };
  const poses = d.frames.map(f => Object.fromEntries(KEYS.map(k => { const i = d.keys.indexOf(k); return [k, i < 0 ? 0 : n(f[i])]; }))); return { fps: d.fps, poses, turn: poses.map((_, i) => n(d.turn?.[i] ?? 0)), x: poses.map((_, i) => n(d.x?.[i] ?? 0)), laps: d.laps || 0, loop: !!d.loop, seconds: (poses.length - 1) / d.fps };
}
/* A ready-to-use file for the game: pose(p) gives the same kind of pose as play() in moves.js, with p from 0 to 1. */
export function toModule(clip, name, counts) {
  const d = pack(clip, name, counts), say = String(name).replace(/[*/\r\n]/g, " ");
  return `// ${say}: captured from video with the Rink Rush motion capture app. ${counts ? counts + " counts." : clip.seconds.toFixed(2) + " seconds."}
// To use it in moves.js: import * as captured from "./${fileName(name)}.js", then at the top of play() add
//   if (name === captured.NAME) return foot === "R" ? mirror(captured.pose(p)) : captured.pose(p);
// turn(p) is how far the skater has turned (flip its sign for the right foot) and travel(p) is metres to the side.
export const NAME = ${JSON.stringify(name)}, COUNTS = ${counts || "null"}, SECONDS = ${round(clip.seconds)}, LOOPS = ${clip.loop};
const KEYS = ${JSON.stringify(KEYS)};
const FRAMES = [
${d.frames.map(f => "  " + JSON.stringify(f)).join(",\n")}
];
const TURN = ${JSON.stringify(d.turn)};
const TRAVEL = ${JSON.stringify(d.x)};
const spot = p => { const f = Math.max(0, Math.min(1, p)) * (FRAMES.length - 1), i = Math.min(FRAMES.length - 2, Math.floor(f)); return [i, f - i]; };
const read = (list, p) => { const [i, t] = spot(p); return list[i] + (list[i + 1] - list[i]) * t; };
export function pose(p) { const [i, t] = spot(p), a = FRAMES[i], b = FRAMES[i + 1], o = {}; KEYS.forEach((k, n) => { o[k] = a[n] + (b[n] - a[n]) * t; }); return o; }
export const turn = p => read(TURN, p), travel = p => read(TRAVEL, p);
`;
}
export const fileName = name => String(name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "move";
