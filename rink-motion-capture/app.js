// The app: the clip on one side, the skater on the other, and one timeline for both.
import { solve, cut, at, findLoop, pack, unpack, toModule, fileName, DEFAULTS } from "./solve.js";
import { load, capture } from "./tracker.js";
import { makeStage } from "./stage.js";
import { groove } from "./moves.js";
const $ = id => document.getElementById(id), video = $("video"), STORE = "rinkrush-mocap", LONG = 60;
const read = () => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } }, kept = read();
const state = { body: kept.body === "girl" ? "girl" : "guy", feel: { ...DEFAULTS, ...(kept.feel || {}), mirror: false }, loop: false, counts: 0, bpm: kept.bpm || 112, saved: Array.isArray(kept.saved) ? kept.saved : [],
  take: null, motion: null, move: null, solo: null, from: 0, to: 1, tap: null, mode: "with", playing: false, clock: 0, busy: false };
const store = () => { try { localStorage.setItem(STORE, JSON.stringify({ body: state.body, feel: state.feel, bpm: state.bpm, saved: state.saved })); return true; } catch { return false; } };
const say = text => { $("say").textContent = text; }, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const PLAY = "M7 4.500v15L19.500 12Z", PAUSE = "M7 5v14M17 5v14";
const length = () => state.solo ? state.solo.seconds : video.duration || 1;

/* ---------- the clip ---------- */
let link = null;
async function openFile(file) {
  if (!file || state.busy) return;
  if (/\.json$/i.test(file.name) || file.type === "application/json") { try { const d = JSON.parse(await file.text()); openMove(d); } catch (e) { say(e instanceof SyntaxError ? "That file isn't a motion file." : e.message); } return; }
  stop(); if (link) URL.revokeObjectURL(link); link = URL.createObjectURL(file); Object.assign(state, { take: null, motion: null, move: null, solo: null, tap: null, mode: "with" });
  say("Opening the clip"); video.src = link; video.load();
  try { await new Promise((ok, no) => { const bad = () => no(Error("This clip won't play here. Export it as an H.264 MP4 (on a Mac: QuickTime, File, Export As, 1080p) and try again.")); video.onloadeddata = ok; video.onerror = bad; setTimeout(bad, 20000); }); } catch (e) { video.hidden = $("bones").hidden = true; $("drop").hidden = false; $("another").hidden = true; ready(); return say(e.message); }
  if (!Number.isFinite(video.duration)) { video.currentTime = 1e7; await new Promise(r => { video.ondurationchange = r; setTimeout(r, 3000); }); video.currentTime = 0; }
  if (!Number.isFinite(video.duration) || !video.videoWidth) { ready(); return say("This clip has no picture I can read. Try another one."); }
  $("name").value = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 40); $("drop").hidden = true; video.hidden = $("bones").hidden = false; $("another").hidden = false; $("follow").hidden = false; state.from = 0; state.to = Math.min(video.duration, 20); if (video.currentTime) video.currentTime = 0;
  ready(); say(video.duration > 20 ? "Drag the gold handles around the part you want, then copy the motion." : "Drag the gold handles to trim it, then copy the motion."); load().catch(() => {});
}
$("file").onchange = e => { openFile(e.target.files[0]); e.target.value = ""; }; $("another").onclick = () => $("file").click(); $("open").onclick = () => { $("shelf").close(); $("file").click(); };
for (const t of ["dragenter", "dragover"]) addEventListener(t, e => { e.preventDefault(); $("drop").classList.add("over"); }); addEventListener("dragleave", e => { if (!e.relatedTarget) $("drop").classList.remove("over"); }); addEventListener("drop", e => { e.preventDefault(); $("drop").classList.remove("over"); openFile(e.dataTransfer.files[0]); });

/* Where the picture sits inside its box, since it keeps its shape. */
const frameBox = () => { const c = $("bones"), w = c.clientWidth, h = c.clientHeight, k = Math.min(w / video.videoWidth, h / video.videoHeight), pw = video.videoWidth * k, ph = video.videoHeight * k; return { w, h, x: (w - pw) / 2, y: (h - ph) / 2, pw, ph }; };
$("bones").onclick = e => { if (state.busy || !video.videoWidth) return; const b = frameBox(), x = (e.offsetX - b.x) / b.pw, y = (e.offsetY - b.y) / b.ph; if (x < 0 || x > 1 || y < 0 || y > 1) return; stop(); state.tap = { x, y, t: video.currentTime }; state.stale = true; if (state.tap.t < state.from || state.tap.t > state.to) state.tap.t = clamp(state.tap.t, state.from, state.to); $("follow").hidden = true; say("Following that skater. Now copy the motion."); ready(); };
const LEFT = [[11, 13], [13, 15], [23, 25], [25, 27], [27, 29], [29, 31], [27, 31]], RIGHT = LEFT.map(p => p.map(i => i + 1)), MIDDLE = [[11, 12], [23, 24], [11, 23], [12, 24]];
function drawBones(live) {
  const c = $("bones"); if (c.hidden) return; const b = frameBox(), r = Math.min(2, devicePixelRatio || 1); if (c.width !== Math.round(b.w * r) || c.height !== Math.round(b.h * r)) { c.width = Math.round(b.w * r); c.height = Math.round(b.h * r); } const g = c.getContext("2d"); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, b.w, b.h); g.lineCap = "round";
  if (state.tap && (state.stale || !state.take)) { g.strokeStyle = "#ffc62e"; g.lineWidth = 4; g.beginPath(); g.arc(b.x + state.tap.x * b.pw, b.y + state.tap.y * b.ph, 22, 0, 7); g.stroke(); }
  const f = live || (state.take && state.take.frames[Math.round((video.currentTime - state.take.start) * state.take.fps)]); if (!f) return; const p = i => [b.x + f.n[i][0] * b.pw, b.y + f.n[i][1] * b.ph];
  for (const [w, dark] of [[7, true], [3.500, false]]) for (const [list, color] of [[MIDDLE, "#ffffff"], [LEFT, "#4fe3ff"], [RIGHT, "#ffc62e"]]) { g.strokeStyle = dark ? "#070e21" : color; g.lineWidth = w; for (const [i, j] of list) { g.globalAlpha = Math.min(f.w[i][3], f.w[j][3]) < .4 ? .35 : 1; g.beginPath(); g.moveTo(...p(i)); g.lineTo(...p(j)); g.stroke(); } } g.globalAlpha = 1;
}

/* ---------- copying the motion ---------- */
$("copy").onclick = async () => {
  if (state.busy) { state.halt = true; $("copy").disabled = true; return; }
  stop(); const start = state.from, end = Math.min(state.to, state.from + LONG); if (end - start < .3) return say("Pick at least a third of a second."); state.busy = true; state.halt = false; state.solo = null; ready(); const began = performance.now();
  try {
    say("Getting the body tracker ready"); await load(p => say(`Getting the body tracker ready: ${Math.round(p * 100)}%`));
    const take = await capture(video, { start, end, tap: state.tap, stopped: () => state.halt, step(p, f) { const left = (performance.now() - began) / p * (1 - p) / 1000; say(`Copying the motion: ${Math.round(p * 100)}%${p > .08 ? `, about ${Math.max(1, Math.round(left))} s left` : ""}`); drawBones(f); head(video.currentTime); } });
    if (!take) say("Stopped. Nothing was changed."); else {
      const motion = solve(take.frames, take.fps, { ...state.feel, aspect: take.aspect }); if (!motion) say("I couldn't find a skater in that part. Click them in the clip, or use a part where their whole body shows.");
      else { state.take = take; state.motion = motion; state.stale = false; state.to = Math.min(state.to, take.start + (take.frames.length - 1) / take.fps); state.mode = "with"; $("follow").hidden = true; refresh(); say(report(take)); await new Promise(r => { video.onseeked = r; video.currentTime = state.from; setTimeout(r, 500); }); video.onseeked = null; stage?.jump(); state.busy = false; ready(); play(); }
    }
  } catch (e) { console.error(e); say(e.message || "Something went wrong. Try again."); }
  state.busy = false; ready();
};
function report(take) {
  const n = take.frames.length, found = take.frames.filter(Boolean), pc = Math.round(found.length / n * 100), feet = found.filter(f => Math.min(f.w[27][3], f.w[28][3], f.w[31][3], f.w[32][3]) < .4).length / n;
  return `Got it. Found the skater in ${pc}% of the frames${feet > .15 ? `, but the skates were hard to see in ${Math.round(feet * 100)}%, so check the feet` : ""}.`;
}
/* Work the pose out again from the tracked points. Quick, so it runs on every change of a slider. */
function refresh() {
  if (state.take) state.motion = solve(state.take.frames, state.take.fps, { ...state.feel, aspect: state.take.aspect }); if (!state.motion) return;
  const { fps } = state.motion, t0 = state.take ? state.take.start : 0; state.move = cut(state.motion, (state.from - t0) * fps, (state.to - t0) * fps, state.loop); strip(); marks();
}
let soon = 0; const later = () => { cancelAnimationFrame(soon); soon = requestAnimationFrame(refresh); };

/* ---------- the timeline ---------- */
function strip() {
  const c = $("strip"), w = c.width = Math.max(2, Math.round(c.clientWidth)), h = c.height = Math.max(2, Math.round(c.clientHeight)), g = c.getContext("2d"), T = length(); g.clearRect(0, 0, w, h); const m = state.motion; if (!m) return; const t0 = state.take ? state.take.start : 0;
  for (let px = 0; px < w; px++) { const i = Math.round((px / w * T - t0) * m.fps); if (i < 1 || i >= m.poses.length) continue; const a = m.poses[i - 1], b = m.poses[i]; let v = 0; for (const k of ["FLx", "FLy", "FLz", "FRx", "FRy", "FRz", "Px", "Py", "ALs", "ALa", "ARs", "ARa"]) v += Math.abs(a[k] - b[k]); const tall = Math.min(1, .12 + v * 1.6) * h; g.fillStyle = m.seen && !m.seen[i] ? "#ff5a6e" : "#4fe3ff"; g.globalAlpha = .75; g.fillRect(px, (h - tall) / 2, 1, tall); }
}
function marks() { const T = length(); $("from").value = state.from / T; $("to").value = state.to / T; $("span").style.left = state.from / T * 100 + "%"; $("span").style.right = (1 - state.to / T) * 100 + "%"; for (const [id, t] of [["from", state.from], ["to", state.to]]) $(id).setAttribute("aria-valuetext", t.toFixed(1) + " seconds"); }
const head = t => { $("head").style.left = clamp(t / length(), 0, 1) * 100 + "%"; $("time").textContent = `${t.toFixed(1)} / ${length().toFixed(1)} s`; };
const inTake = () => state.solo || (state.take && !state.stale && state.from >= state.take.start - .04 && state.to <= state.take.start + (state.take.frames.length - 1) / state.take.fps + .04);
function trim(which) {
  const T = length(), v = +$(which).value * T; if (which === "from") state.from = Math.min(v, state.to - .3); else state.to = Math.max(v, state.from + .3); state.from = Math.max(0, state.from); state.to = Math.min(T, state.to); marks(); go(which === "from" ? state.from : state.to);
  if (state.motion && inTake()) later(); ready(); if (!state.solo && state.to - state.from > LONG) say(`Only the first ${LONG} seconds after the start will be copied.`); else if (state.take && !inTake()) say("This part hasn't been copied yet. Press Copy the motion.");
}
$("from").oninput = () => trim("from"); $("to").oninput = () => trim("to");
function go(t) { stop(); t = clamp(t, 0, length()); if (state.solo || state.mode === "alone") { state.mode = state.solo ? "alone" : "with"; } if (state.solo) state.clock = clamp(t - state.from, 0, state.move.seconds); else if (video.duration) video.currentTime = Math.min(t, video.duration - .001); sides(); head(t); }
{ let on = false; const to = e => { const r = $("track").getBoundingClientRect(); go((e.clientX - r.left) / r.width * length()); }; $("track").addEventListener("pointerdown", e => { if (e.target.tagName === "INPUT" || state.busy || (!video.duration && !state.solo)) return; on = true; $("track").setPointerCapture(e.pointerId); to(e); }); $("track").addEventListener("pointermove", e => on && to(e)); for (const t of ["pointerup", "pointercancel"]) $("track").addEventListener(t, () => { on = false; }); }

/* ---------- playing ---------- */
const moveTime = () => state.counts ? state.counts * 60 / state.bpm : state.move?.seconds || 1;
function icon() { $("play").setAttribute("aria-label", state.playing ? "Pause" : "Play"); $("play").querySelector("path").setAttribute("d", state.playing ? PAUSE : PLAY); }
function stop() { state.playing = false; video.pause(); icon(); }
function play() { if (state.busy) return; if (state.mode === "alone" && !state.move) state.mode = "with"; if (state.mode === "with" && !video.duration) return; state.playing = true; if (state.mode === "with") { if (video.currentTime < state.from - .02 || video.currentTime > state.to - .05) { video.currentTime = state.from; stage?.jump(); } video.play().catch(stop); } else video.pause(); icon(); }
$("play").onclick = () => state.playing ? stop() : play();
function sides() { $("with").setAttribute("aria-pressed", state.mode === "with"); $("alone").setAttribute("aria-pressed", state.mode === "alone"); }
$("with").onclick = () => { stop(); state.mode = "with"; sides(); play(); }; $("alone").onclick = () => { stop(); state.mode = "alone"; state.clock = 0; stage?.jump(); sides(); play(); };

/* ---------- the controls ---------- */
function fill() { for (const k of ["smooth", "energy", "tilt"]) $(k).value = state.feel[k]; for (const k of ["mirror", "turns", "travel"]) $(k).checked = state.feel[k]; $("loop").checked = state.loop; $("counts").value = state.counts; $("bpm").value = state.bpm; for (const b of $("who").children) b.setAttribute("aria-pressed", b.dataset.body === state.body); sides(); }
for (const k of ["smooth", "energy", "tilt"]) $(k).oninput = () => { state.feel[k] = +$(k).value; store(); later(); }; for (const k of ["mirror", "turns", "travel"]) $(k).onchange = () => { state.feel[k] = $(k).checked; store(); later(); };
$("reset").onclick = () => { state.feel = { ...DEFAULTS }; store(); fill(); later(); };
$("loop").onchange = () => { state.loop = $("loop").checked; refresh(); if (state.loop) $("alone").click(); }; $("counts").onchange = () => { state.counts = +$("counts").value; if (state.counts) $("alone").click(); }; $("bpm").onchange = () => { state.bpm = clamp(Math.round(+$("bpm").value) || 112, 60, 180); $("bpm").value = state.bpm; store(); };
$("find").onclick = () => { const m = state.motion, most = 8; if (!m || m.poses.length < m.fps * 1.2) return say("Copy a bit more of the clip first. A loop needs over a second."); const l = findLoop(m, 1, most), t0 = state.take ? state.take.start : 0; if (!l) return say("No good loop in this part. Try a longer piece."); state.from = t0 + l.a / m.fps; state.to = t0 + l.b / m.fps; state.loop = true; fill(); refresh(); ready(); $("alone").click(); say(`Best loop: ${((l.b - l.a) / m.fps).toFixed(1)} seconds.`); };
/* What can be pressed right now. */
function ready() {
  const has = !!state.move && !state.busy, clip = !!video.duration && !video.hidden && !state.solo; $("feel").disabled = !has || !!state.solo; $("beat").disabled = $("out").disabled = !has; $("play").disabled = state.busy || (!clip && !state.solo); $("from").disabled = $("to").disabled = state.busy || (!clip && !state.solo); $("with").disabled = !!state.solo; $("another").disabled = $("mine").disabled = state.busy;
  const b = $("copy"); b.disabled = !clip && !state.busy; b.textContent = state.busy ? "Stop" : state.take && !inTake() ? "Copy this part" : state.take ? "Copy again" : "Copy the motion"; if (!state.busy) { marks(); strip(); } fill();
}

/* ---------- keeping moves ---------- */
const named = () => $("name").value.trim() || "New move", current = () => pack(state.move, named(), state.counts);
$("save").onclick = () => { const d = current(), i = state.saved.findIndex(m => m.name.toLowerCase() === d.name.toLowerCase()), was = [...state.saved]; if (i >= 0) state.saved[i] = d; else state.saved.unshift(d); if (store()) say(`${d.name} is ${i >= 0 ? "updated" : "saved"} in My moves.`); else { state.saved = was; say("There's no room left to save here. Download the motion file, or delete an old move."); } };
let files = null; window.claude?.use?.("downloads").then(d => { files = d; }).catch(() => {});
async function give(filename, text, type) {
  const script = files && filename.endsWith(".js"); if (script) filename += ".txt"; // Claude won't save a .js file, so it goes out as text
  try { if (files) await files.save({ filename, data: new Blob([text], { type }) }); else if (!window.claude) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } else return say("Downloads aren't available here. Use Copy code instead."); say(script ? `${filename} is saved. Take .txt off the end of its name before you put it in the game.` : `${filename} is saved.`); } catch (e) { console.warn(e); say("The file wasn't saved. You can use Copy code instead."); }
}
$("game").onclick = () => give(fileName(named()) + ".js", toModule(state.move, named(), state.counts), "text/javascript"); $("json").onclick = () => give(fileName(named()) + ".json", JSON.stringify(current()), "application/json");
$("code").onclick = async () => { try { await navigator.clipboard.writeText(toModule(state.move, named(), state.counts)); say("Copied. Paste it into your Rink Rush chat, or save it as " + fileName(named()) + ".js beside moves.js."); } catch { say("Copying was blocked. Use Download for the game."); } };
function openMove(d) { const m = unpack(d); stop(); if (link) { URL.revokeObjectURL(link); link = null; video.removeAttribute("src"); video.load(); } video.hidden = $("bones").hidden = $("follow").hidden = $("another").hidden = true; $("drop").hidden = false; Object.assign(state, { take: null, motion: { ...m, seen: null }, solo: m, move: m, tap: null, from: 0, to: m.seconds, loop: false, counts: [2, 4, 8, 16].includes(+d.counts) ? +d.counts : 0, mode: "alone", clock: 0 }); $("name").value = String(d.name || "").slice(0, 40); state.loop = m.loop; stage?.jump(); ready(); say(`${named()} is on the floor.`); play(); }
function shelf() {
  $("list").replaceChildren(...(state.saved.length ? state.saved.map((m, i) => { const r = document.createElement("div"), o = document.createElement("button"), x = document.createElement("button"), s = document.createElement("small"); r.className = "row"; o.type = x.type = "button"; o.textContent = m.name; s.textContent = `${((m.frames.length - 1) / m.fps).toFixed(1)} seconds${m.counts ? `, ${m.counts} counts` : ""}${m.loop ? ", loops" : ""}`; o.append(s); o.onclick = () => { $("shelf").close(); try { openMove(m); } catch (e) { say(e.message); } }; x.textContent = "Delete"; let sure = false; x.onclick = () => { if (!sure) { sure = true; x.textContent = "Sure?"; setTimeout(() => { sure = false; x.textContent = "Delete"; }, 2500); return; } state.saved.splice(i, 1); store(); shelf(); }; r.append(o, x); return r; }) : [Object.assign(document.createElement("p"), { textContent: "Nothing saved yet. Copy a motion, name it and press Save." })]));
}
$("mine").onclick = () => { shelf(); $("shelf").showModal(); }; $("close").onclick = () => $("shelf").close();
addEventListener("keydown", e => {
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName) && document.activeElement.type !== "checkbox" || $("shelf").open || state.busy || e.metaKey || e.ctrlKey) return; const t = state.solo ? state.from + state.clock : video.currentTime;
  if (e.code === "Space" && document.activeElement?.tagName !== "BUTTON" && !$("play").disabled) { e.preventDefault(); $("play").click(); } else if ((e.code === "ArrowLeft" || e.code === "ArrowRight") && !$("play").disabled) { e.preventDefault(); go(t + (e.code === "ArrowLeft" ? -1 : 1) / 30); } else if ((e.code === "KeyI" || e.code === "KeyO") && !$("from").disabled) { const id = e.code === "KeyI" ? "from" : "to"; $(id).value = t / length(); trim(id); }
});

/* ---------- every frame ---------- */
let stage = null, last = 0, wasClip = -1;
function frame(now) {
  requestAnimationFrame(frame); if (document.hidden || state.busy && now - last < 200) return; const dt = Math.min(.05, (now - last) / 1000 || 0), time = now / 1000; last = now;
  if (!state.busy && !video.hidden) { if (state.playing && state.mode === "with" && (video.currentTime >= state.to - .02 || video.ended)) { video.currentTime = state.from; if (video.paused) video.play().catch(stop); stage.jump(); } drawBones(); }
  let s, beat = time * state.bpm / 60, n = "", happy = false;
  if (state.move && state.mode === "alone") {
    const T = moveTime(); if (state.playing) { state.clock += dt; if (state.clock >= T) { state.clock %= T; if (!state.move.loop) stage.jump(); } happy = true; } const p = clamp(state.clock / T, 0, 1); s = at(state.move, p * state.move.seconds); if (state.counts) { beat = state.clock * state.bpm / 60; n = String(Math.floor(p * state.counts * .9999) % 8 + 1); } head(state.from + p * (state.to - state.from));
  } else if (state.motion && state.take && !state.busy) { const t = video.currentTime; if (Math.abs(t - wasClip) > .25) stage.jump(); wasClip = t; s = at({ ...state.motion }, t - state.take.start); happy = state.playing; head(t); }
  else { s = { pose: groove(beat % 4, beat, .4), turn: .25, x: 0 }; if (!state.busy) head(video.duration ? video.currentTime : 0); }
  if ($("count").textContent !== n) $("count").textContent = n; stage.draw(s, beat, dt, time, happy);
}
async function dress(body) { $("loading").hidden = false; try { await stage.wear(body, p => { $("loading").textContent = `Loading the skater ${Math.round(p * 100)}%`; }); state.body = body; store(); $("loading").hidden = true; } catch (e) { console.warn(e); $("loading").textContent = "That skater couldn't load. Try again."; throw e; } fill(); }
for (const b of $("who").children) b.onclick = () => dress(b.dataset.body).catch(() => {});
new ResizeObserver(() => strip()).observe($("track"));
ready(); window.mocap = { state, openFile, openMove, refresh, get stage() { return stage; } };
try { stage = makeStage($("rink")); await dress(state.body); window.started = true; requestAnimationFrame(frame); } catch (e) { console.error(e); noStart(); }

/* A new version of the app reloads the page. Carry the move being worked on across. */
window.claude?.hot?.snapshot?.(() => state.move ? { now: current() } : {}); { const back = d => { if (d?.now) try { openMove(d.now); } catch {} }; if (window.claude?.hot?.ready) window.claude.hot.ready(back); }

/* ---------- as a desktop app ---------- */
window.claude?.use?.("desktop").then(async d => {
  if (!d) return; if (d.app) { const c = document.createElement("canvas"), g = c.getContext("2d"), i = new Image(); c.width = c.height = 256; i.src = "logo.webp"; await i.decode(); g.fillStyle = "#0b1a4a"; g.beginPath(); g.roundRect(8, 8, 240, 240, 54); g.fill(); g.drawImage(i, 18, 128 - 220 * i.height / i.width / 2, 220, 220 * i.height / i.width); await d.app.dock.setIcon(c.toDataURL("image/png")); await d.window?.setOptions({ width: 1320, height: 900, minWidth: 900, minHeight: 680, backgroundColor: "#070e21" }); return; }
  const b = $("install"), offer = s => { b.hidden = !(s === "available" || (s === "installed" && d.install.open)); b.textContent = s === "installed" ? "Open the app" : "Install as app"; b.onclick = () => d.install[s === "installed" ? "open" : "request"]().then(r => { if (r === "installed") offer(r); }).catch(console.warn); }; offer(await d.install.state());
}).catch(e => console.warn("Desktop", e));
