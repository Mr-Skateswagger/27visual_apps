// The rink with a skater in it. Everything drawn here comes from the game itself.
import * as THREE from "three";
import { Skater } from "./skater.js";
import { draw, RIM, INK } from "./paint.js";
import { rim, rimL, rimPower } from "./toon.js";
import { makeRink } from "./rink.js";
import { makeShow } from "./show.js";
import { START, embody } from "./looks.js";

export function makeStage(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" }), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(34, 1, .1, 60); scene.background = new THREE.Color("#160a1c"); camera.layers.enable(1);
  const key = new THREE.DirectionalLight("#fff0dc", 2); scene.add(new THREE.AmbientLight("#ffe9f0", 1.35), key, key.target);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap; renderer.shadowMap.autoUpdate = false; key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 2; key.shadow.bias = -.0006; key.shadow.normalBias = .018; Object.assign(key.shadow.camera, { left: -1.25, right: 1.25, top: 1.35, bottom: -1.35, near: .5, far: 12 });
  const rink = makeRink(scene, renderer), crowd = makeShow(scene), skater = new Skater(); rink.room("night"); crowd.room("night"); scene.add(skater.root);
  rim.value.set("#e06bd8"); rimL.value.set("#46cfcb"); RIM.R.value.set("#e06bd8"); RIM.L.value.set("#46cfcb"); rimPower.value = .85; RIM.on.value = 1;
  let W = 1, H = 1, orbit = 0, zoom = 1, sharp = Math.min(devicePixelRatio || 1, 2), slow = 0, seen = 0, blink = 2, fresh = true; const here = new THREE.Vector3(), eye = new THREE.Vector3(0, 1.3, 5), aim = new THREE.Vector3(0, .92, 0), want = new THREE.Vector3(), seat = new THREE.Vector3(), calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const size = () => { const r = canvas.parentElement.getBoundingClientRect(); W = Math.max(2, r.width); H = Math.max(2, r.height); renderer.setPixelRatio(sharp); renderer.setSize(W, H, false); camera.aspect = W / H; camera.updateProjectionMatrix(); }; const watch = new ResizeObserver(size); watch.observe(canvas.parentElement); size();
  let drag = null; canvas.addEventListener("pointerdown", e => { drag = e.clientX; canvas.setPointerCapture(e.pointerId); }); canvas.addEventListener("pointermove", e => { if (drag !== null) { orbit -= (e.clientX - drag) * .009; drag = e.clientX; } }); for (const t of ["pointerup", "pointercancel"]) canvas.addEventListener(t, () => { drag = null; });
  canvas.addEventListener("wheel", e => { e.preventDefault(); zoom = Math.max(.55, Math.min(1.35, zoom * Math.exp(e.deltaY * .0012))); }, { passive: false });
  return {
    skater, renderer, wear: (body, step) => skater.wear(embody(START, body), step), jump() { fresh = true; }, set orbit(v) { orbit = v; fresh = true; },
    /* s: { pose, turn, x }.  beat: for the lights and the crowd.  dt: seconds since the last picture. */
    draw(s, beat, dt, time, happy) {
      if (dt < .2) { slow += dt; if (++seen === 90) { if (slow / 90 > .028 && sharp > .9) { sharp = Math.max(.9, sharp * .8); size(); } slow = seen = 0; } }
      const root = skater.root, step = Math.max(dt, .0001); here.set(s.x, 0, 0); root.position.copy(here); root.rotation.set(0, s.turn, 0);
      let mood = happy ? "smile" : "calm"; if (!happy && time > blink) { mood = "blink"; if (time > blink + .11) blink = time + 2 + Math.random() * 3; } skater.mood(mood);
      if (fresh) for (let i = 0; i < 10; i++) skater.update(s.pose, .05, 40, 0); else skater.update(s.pose, step, 34, 0);
      const half = Math.tan(camera.fov * Math.PI / 360), d = Math.max(3.4, 2.35 / (2 * half), 1.9 / (2 * half * camera.aspect)) * zoom, f = fresh ? 1 : 1 - Math.exp(-dt * 6); fresh = false;
      eye.lerp(want.set(here.x * .9 + Math.sin(orbit) * d, 1.25, Math.cos(orbit) * d), f); aim.lerp(want.set(here.x * .9, .93, 0), f); camera.position.copy(eye); camera.lookAt(aim);
      key.target.position.copy(here).setY(1); key.position.copy(eye).sub(here).setY(0).normalize().applyAxisAngle(camera.up, .62).multiplyScalar(4.2).add(here).setY(4.9); renderer.shadowMap.needsUpdate = true; INK.value = Math.max(.42, Math.min(1.35, eye.distanceTo(aim) * .2));
      const L = skater.world.L, R = skater.world.R, phase = beat - Math.floor(beat), hit = calm ? .3 : Math.pow(1 - phase, 3); if (dt && !fresh) { rink.trail("L", L, .3, "#a8d63a"); rink.trail("R", R, .3, "#a8d63a"); }
      seat.copy(skater.pelvis); const near = 1 - THREE.MathUtils.smoothstep(seat.y, .2, .7); root.localToWorld(seat).setY(near);
      rink.update({ beat: beat + 64, hit, flow: .5, dt, me: here, seat, L, R, ring: 0, wind: false, calm, stage: 0 });
      crowd.update({ beat: beat + 64, phase, hit, slow: 0, hype: happy ? .7 : .35, stage: 0, fire: null, blue: 0, charge: 0, quiet: false, eye, dt, me: here, on: false, calm, px: renderer.domElement.height / (2 * half) });
      draw(renderer, scene, camera, root);
    }
  };
}
