// motion-studio 2.5D sets: paper-cutout characters drawn in code, standing in toon-lit 3D sets built from primitives,
// shot by a camera that moves on the narrator's words. Load after kit.js, figure.js and three.min.js (three.js r159,
// MIT, vendored as scripts/three.min.js with its LICENSE beside it).
//
// The genre (2D cutouts in simple 3D rooms) is reverse-engineered from a public description of how such videos are made
// (an X article on 2.5D stickman channels, 2026-11-24); no code, character or look was copied from it. Its kit shipped
// with no licence, so nothing of it is used. The cast, palette and sets here are motion-studio's own.
//
// Everything is a pure function of t, like every other scene: S3.build(s, opts) makes a scene once, S3.draw(scene, t)
// poses the cast, moves the camera and renders into the segment's own canvas. One WebGL renderer is shared by every
// set3d segment in the film (browsers cap live WebGL contexts at about 16).
//
// Units are metres, y up; the set's floor is y = 0, the camera looks down -z by default. Poses are figure.js poses
// (F.POSES names or literal objects of joint angles), keyed with F.at, so pose timing, anticipation and overshoot behave
// exactly as on a stage. Cutouts are drawn side-on (profile or three-quarter), facing left or right, like stage figures.
(function () {
  const K = window.K, F = window.F;
  const S3 = window.S3 = {};
  if (!window.THREE) { S3.missing = true; return; }
  const T = window.THREE, D = Math.PI / 180;

  // ── palette (the pack's own; script.json "set3d": {"palette": {...}} overrides any key) ─────────────────────────
  S3.PALETTE = {
    ink: "#232733", paper: "#f6eedd", floor: "#d8c4a0", floorAlt: "#cbb38c", wall: "#8fb5ad", wallAlt: "#e7b54f",
    trim: "#f3e6c8", wood: "#a2683f", woodDark: "#7c4c2d", sky: "#bcdbe4", glass: "#d9eef2", leaf: "#4f8a5b",
    leafAlt: "#6aa36f", pot: "#c9623f", metal: "#9aa3ad", road: "#5d6270", line: "#efe3c2", brick: "#c77b57",
    brickAlt: "#b5694a", roof: "#5b6f8f", lamp: "#ffe3a3", rug: "#9c8cc7", book1: "#d9573b", book2: "#3f7f9a",
    book3: "#e7b54f", screen: "#2f3b4d", cloud: "#ffffff", car: "#d9573b", carAlt: "#3f7f9a",
  };
  // ── the cast: motion-studio's own paper dolls. Chunky, big-headed, a cream paper border round the whole figure and an
  // ink line round every part, so they read as cut paper standing in a lit model set. "back": true turns any of them away
  // from the camera (a faceless hero, Shoestring's rule) ─────────────────────────────────────────────────────────────
  S3.LOOKS = {
    ada: { skin: "#f0c9a6", hair: "#3b2a22", hairStyle: "bun", shirt: "#3f8f86", pants: "#2f3b4d", shoes: "#232733" },
    bo:  { skin: "#c98f66", hair: "#232733", hairStyle: "cap", cap: "#e7b54f", shirt: "#e7b54f", pants: "#4b5d7a", shoes: "#5b3a2a" },
    cy:  { skin: "#8d5b3c", hair: "#1d1a17", hairStyle: "curls", shirt: "#d9573b", pants: "#3a3f4b", shoes: "#232733" },
    dee: { skin: "#f3d4b8", hair: "#a8763f", hairStyle: "bob", shirt: "#9c8cc7", pants: "#5d6270", shoes: "#7c4c2d" },
    eli: { skin: "#e0ac86", hair: "#6b4a2e", hairStyle: "crop", shirt: "#f6eedd", pants: "#3f7f9a", shoes: "#232733", tie: "#d9573b" },
  };

  // ── cutout drawing (2D canvas). Figure units are px on a 512 x 768 canvas; the feet stand on y = GROUND ──────────────
  const CW = 512, CH = 768, GROUND = 744, HEAD = 62, TORSO = 150, UARM = 74, FARM = 70, THIGH = 92, SHIN = 92;
  S3.FIG_H = 1.75;                                   // metres from sole to crown of a standing cutout
  const PX_H = 2 * HEAD + 10 + TORSO + THIGH + SHIN + 14;   // crown to sole in px when standing straight
  const PLANE_H = CH / PX_H * S3.FIG_H, PLANE_W = PLANE_H * CW / CH;
  const shade = (hex, k) => { const n = parseInt(hex.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255].map(v => Math.round(Math.max(0, Math.min(255, v * k))));
    return "#" + c.map(v => v.toString(16).padStart(2, "0")).join(""); };
  const dir = a => [Math.sin(a * D), Math.cos(a * D)];      // 0 = straight down, positive toward the facing side

  function capsule(ctx, pts, w, fill, ink, paper, pass) {
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]); for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    if (pass === 0) { ctx.strokeStyle = paper; ctx.lineWidth = w + 30; ctx.stroke(); return; }
    ctx.strokeStyle = ink; ctx.lineWidth = w + 9; ctx.stroke(); ctx.strokeStyle = fill; ctx.lineWidth = w; ctx.stroke();
  }
  function blob(ctx, path, fill, ink, paper, pass, lw = 4.5) {
    if (pass === 0) { ctx.strokeStyle = paper; ctx.lineWidth = 30; ctx.lineJoin = "round"; ctx.stroke(path); ctx.fillStyle = paper; ctx.fill(path); return; }
    ctx.fillStyle = fill; ctx.fill(path); ctx.strokeStyle = ink; ctx.lineWidth = lw; ctx.lineJoin = "round"; ctx.stroke(path);
  }
  function circle(x, y, r) { const p = new Path2D(); p.arc(x, y, r, 0, Math.PI * 2); return p; }

  // the hair, cap and back of head, drawn on a head of radius HEAD centred at (hx, hy), facing f (+1 right, -1 left)
  function hair(ctx, L, hx, hy, f, back, ink, paper, pass) {
    const R = HEAD, p = new Path2D(), X = x => hx + x * R * f, Y = y => hy + y * R;
    const st = L.hairStyle;
    if (back) { p.arc(hx, hy, R * 1.02, 0, Math.PI * 2); }
    else if (st === "bun") { p.moveTo(X(-1.02), Y(0.2)); p.bezierCurveTo(X(-1.15), Y(-0.9), X(-0.2), Y(-1.3), X(0.45), Y(-1.08));
      p.bezierCurveTo(X(0.95), Y(-0.85), X(1.05), Y(-0.45), X(1.0), Y(-0.3)); p.bezierCurveTo(X(0.5), Y(-0.62), X(-0.1), Y(-0.55), X(-0.45), Y(-0.2));
      p.bezierCurveTo(X(-0.62), Y(0.05), X(-0.78), Y(0.25), X(-1.02), Y(0.2)); p.closePath();
      p.moveTo(X(-0.55) + R * 0.42, Y(-1.1)); p.arc(X(-0.55), Y(-1.1), R * 0.42, 0, Math.PI * 2); }
    else if (st === "cap") { p.moveTo(X(-1.04), Y(-0.15)); p.bezierCurveTo(X(-1.05), Y(-1.15), X(0.9), Y(-1.2), X(1.0), Y(-0.3));
      p.lineTo(X(1.55), Y(-0.22)); p.bezierCurveTo(X(1.5), Y(-0.08), X(0.7), Y(-0.08), X(-1.04), Y(-0.15)); p.closePath(); }
    else if (st === "curls") { for (let i = 0; i < 9; i++) { const a = Math.PI * (1.0 + i / 8 * 0.95), r = R * 0.36;
        const cx = hx + Math.cos(a) * R * 0.92 * f * (i < 4 ? 1.05 : 1), cy = hy + Math.sin(a) * R * 0.92 - 2; p.moveTo(cx + r, cy); p.arc(cx, cy, r, 0, Math.PI * 2); }
      p.moveTo(X(-1.05), Y(0.3)); p.arc(X(-0.95), Y(0.25), R * 0.33, 0, Math.PI * 2); }
    else if (st === "bob") { p.moveTo(X(-1.1), Y(0.75)); p.bezierCurveTo(X(-1.35), Y(-0.6), X(-0.6), Y(-1.3), X(0.25), Y(-1.18));
      p.bezierCurveTo(X(1.0), Y(-1.05), X(1.18), Y(-0.45), X(1.06), Y(-0.05)); p.bezierCurveTo(X(0.55), Y(-0.6), X(0.0), Y(-0.55), X(-0.38), Y(-0.38));
      p.bezierCurveTo(X(-0.5), Y(0.15), X(-0.42), Y(0.55), X(-0.3), Y(0.82)); p.bezierCurveTo(X(-0.6), Y(0.92), X(-0.95), Y(0.9), X(-1.1), Y(0.75)); p.closePath(); }
    else if (st === "crop") { p.moveTo(X(-1.03), Y(0.0)); p.bezierCurveTo(X(-1.1), Y(-1.0), X(0.1), Y(-1.32), X(0.75), Y(-0.95));
      p.bezierCurveTo(X(1.02), Y(-0.75), X(1.05), Y(-0.5), X(0.98), Y(-0.42)); p.bezierCurveTo(X(0.4), Y(-0.72), X(-0.2), Y(-0.6), X(-0.5), Y(-0.3));
      p.bezierCurveTo(X(-0.7), Y(-0.1), X(-0.85), Y(0.05), X(-1.03), Y(0.0)); p.closePath(); }
    else return;
    blob(ctx, p, st === "cap" && !back ? L.cap : L.hair, ink, paper, pass);
    if (st === "cap" && back) {      // from behind, the cap's crown and its back strap, so a capped head isn't a plain ball
      const c = new Path2D(); c.moveTo(hx - R * 1.04, hy - R * 0.12); c.bezierCurveTo(hx - R * 1.05, hy - R * 1.25, hx + R * 1.05, hy - R * 1.25, hx + R * 1.04, hy - R * 0.12);
      c.bezierCurveTo(hx + R * 0.4, hy - R * 0.3, hx - R * 0.4, hy - R * 0.3, hx - R * 1.04, hy - R * 0.12); c.closePath();
      blob(ctx, c, L.cap, ink, paper, pass);
      if (pass === 1) { ctx.fillStyle = ink; ctx.beginPath(); ctx.ellipse(hx, hy - R * 0.3, R * 0.28, R * 0.09, 0, 0, Math.PI * 2); ctx.fill(); }
    }
    if (st === "cap" && !back && pass === 1) {      // the hair under the cap at the nape
      const n = new Path2D(); n.moveTo(X(-1.0), Y(-0.1)); n.bezierCurveTo(X(-1.08), Y(0.25), X(-0.9), Y(0.45), X(-0.7), Y(0.4)); n.lineTo(X(-0.62), Y(-0.1)); n.closePath();
      blob(ctx, n, L.hair, ink, paper, 1, 3);
    }
  }

  // one frame of one cutout: pose p (a figure.js pose), facing f, `talk` 0..1 opens the mouth
  S3.RES = 2;      // texture pixels per figure unit: close shots fill the frame with a head, so the paper is drawn at 2x
  S3.drawCutout = (ctx, L, p, f = 1, o = {}) => {
    const ink = o.ink || S3.PALETTE.ink, paper = o.paper || S3.PALETTE.paper, back = !!o.back, k = ctx.canvas.width / CW;
    ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height); ctx.setTransform(k, 0, 0, k, 0, 0);
    const cx = CW / 2, crouch = (p.crouch || 0) * (THIGH + SHIN) * 0.55, bob = (p.bob || 0) * 3;
    // legs first, to find where the feet land: the lowest foot stands on the ground
    const leg = (h, k) => { const a = dir(h), b = dir(h + k); return [[0, 0], [a[0] * THIGH * f, a[1] * THIGH], [a[0] * THIGH * f + b[0] * SHIN * f, a[1] * THIGH + b[1] * SHIN]]; };
    const LL = leg(p.lh, p.lk), RL = leg(p.rh, p.rk), drop = Math.max(LL[2][1], RL[2][1]);
    const hip = [cx - 6 * f, GROUND - 12 - drop - bob + crouch * 0];
    const off = q => q.map(([x, y]) => [hip[0] + x, hip[1] + y]);
    const lleg = off(LL), rleg = off(RL);
    const lean = (p.lean || 0) * D, sh = [hip[0] + Math.sin(lean) * TORSO * f, hip[1] - Math.cos(lean) * TORSO];
    const hl = lean + (p.head || 0) * D, neck = [sh[0] + Math.sin(lean) * 10 * f, sh[1] - Math.cos(lean) * 10];
    const hc = [neck[0] + Math.sin(hl) * (HEAD - 4) * f, neck[1] - Math.cos(hl) * (HEAD - 4)];
    const arm = (s, e) => { const a = dir(s), b = dir(s + e); const sp = [sh[0] - 4 * f, sh[1] + 16];
      return [sp, [sp[0] + a[0] * UARM * f, sp[1] + a[1] * UARM], [sp[0] + a[0] * UARM * f + b[0] * FARM * f, sp[1] + a[1] * UARM + b[1] * FARM]]; };
    const larm = arm(p.ls, p.le), rarm = arm(p.rs, p.re);
    const torso = new Path2D(); {
      const w0 = 30, w1 = 44, ux = Math.cos(lean) * f, uy = Math.sin(lean);      // across the torso
      torso.moveTo(hip[0] - ux * w0, hip[1] - uy * w0 * f + 6); torso.lineTo(sh[0] - ux * w1, sh[1] - uy * w1 * f + 12);
      torso.quadraticCurveTo(sh[0], sh[1] - 14, sh[0] + ux * w1, sh[1] + uy * w1 * f + 12); torso.lineTo(hip[0] + ux * w0, hip[1] + uy * w0 * f + 6);
      torso.quadraticCurveTo(hip[0], hip[1] + 22, hip[0] - ux * w0, hip[1] - uy * w0 * f + 6); torso.closePath(); }
    const far = (c) => shade(c, 0.82);
    const shoe = (q, c, pass) => { const [x, y] = q[2], s = new Path2D(); s.ellipse(x + 10 * f, y + 4, 22, 11, 0, 0, Math.PI * 2); blob(ctx, s, c, ink, paper, pass); };
    const hand = (q, pass, c) => blob(ctx, circle(q[2][0], q[2][1], 13), c, ink, paper, pass);
    for (const pass of [0, 1]) {
      // far side (behind the torso), a shade darker
      capsule(ctx, lleg, 30, far(L.pants), ink, paper, pass); shoe(lleg, far(L.shoes), pass);
      capsule(ctx, larm.slice(0, 2), 26, far(L.shirt), ink, paper, pass); capsule(ctx, larm.slice(1), 22, far(L.skin), ink, paper, pass); hand(larm, pass, far(L.skin));
      capsule(ctx, rleg, 30, L.pants, ink, paper, pass); shoe(rleg, L.shoes, pass);
      blob(ctx, torso, L.shirt, ink, paper, pass);
      if (L.tie && !back && pass === 1) { const tp = new Path2D(); const tx = sh[0] + 14 * f, ty = sh[1] + 6;
        tp.moveTo(tx - 6, ty); tp.lineTo(tx + 6, ty); tp.lineTo(tx + 8, ty + 70); tp.lineTo(tx, ty + 82); tp.lineTo(tx - 8, ty + 70); tp.closePath(); blob(ctx, tp, L.tie, ink, paper, 1, 3); }
      capsule(ctx, [neck, [neck[0], neck[1] + 4]], 22, L.skin, ink, paper, pass);
      blob(ctx, circle(hc[0], hc[1], HEAD), back ? L.hair : L.skin, ink, paper, pass);
      hair(ctx, L, hc[0], hc[1], f, back, ink, paper, pass);
      if (!back) { const ear = circle(hc[0] - 0.5 * HEAD * f, hc[1] + 0.12 * HEAD, 11); blob(ctx, ear, L.skin, ink, paper, pass, 3.5); }
      capsule(ctx, rarm.slice(0, 2), 26, L.shirt, ink, paper, pass); capsule(ctx, rarm.slice(1), 22, L.skin, ink, paper, pass); hand(rarm, pass, L.skin);
    }
    if (back) return { hip, head: hc };
    // the face: a three-quarter view toward the facing side. Eyes are tall ovals that squash to a line on a blink and
    // follow `look`; brows tilt from angry (-1) to worried (1); the mouth curves from frown (-1) to smile (1) and opens
    const R = HEAD, lk = (p.look || 0) * 4, ly = (p.lookY || 0) * 4, bl = 1 - Math.min(1, (p.blink || 0));
    const eye = (ex, ey, r) => { ctx.fillStyle = ink; ctx.beginPath(); ctx.ellipse(ex + lk * f, ey + ly, r * 0.62, Math.max(1.6, r * bl), 0, 0, Math.PI * 2); ctx.fill(); };
    const e1 = [hc[0] + 0.42 * R * f, hc[1] - 0.06 * R], e2 = [hc[0] + 0.02 * R * f, hc[1] - 0.06 * R];
    eye(e1[0], e1[1], 9.5); eye(e2[0], e2[1], 8.5);
    ctx.strokeStyle = ink; ctx.lineWidth = 5; ctx.lineCap = "round";
    const brow = (bx, by) => { const b = p.brow || 0; ctx.beginPath(); ctx.moveTo(bx - 11 * f, by + b * 5); ctx.lineTo(bx + 11 * f, by - b * 5); ctx.stroke(); };
    brow(e1[0], e1[1] - 22); brow(e2[0], e2[1] - 21);
    const m = p.mouth || 0, op = Math.max(p.open || 0, o.talk || 0), mx = hc[0] + 0.3 * R * f, my = hc[1] + 0.42 * R;
    if (op > 0.08) { ctx.fillStyle = shade(ink, 1.6); ctx.beginPath(); ctx.ellipse(mx, my + 2, 10 + 4 * Math.abs(m), 3 + 13 * op, 0, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 4; ctx.stroke(); }
    else { ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(mx - 13, my - m * 3); ctx.quadraticCurveTo(mx, my + m * 9, mx + 13, my - m * 3); ctx.stroke(); }
    // cheek
    ctx.fillStyle = "rgba(217,87,59,0.22)"; ctx.beginPath(); ctx.ellipse(hc[0] + 0.5 * R * f, hc[1] + 0.25 * R, 11, 7, 0, 0, Math.PI * 2); ctx.fill();
    return { hip, head: hc };
  };
  S3.CANVAS = [CW, CH]; S3.PLANE = [PLANE_W, PLANE_H];

  // ── toon materials and ink outlines ──────────────────────────────────────────────────────────────────────────────
  let GRAD = null;
  const gradient = () => GRAD || (GRAD = (() => { const d = new Uint8Array([110, 180, 255]);
    const g = new T.DataTexture(d, 3, 1, T.RedFormat); g.minFilter = g.magFilter = T.NearestFilter; g.needsUpdate = true; return g; })());
  const mats = new Map();
  // PBR is the "pbr" render mode (data.render, the cutaway diorama look): matte standard materials with a fine
  // procedural bump instead of the toon ramp, no ink outlines unless a piece asks for one. Set by S3.build per segment.
  let PBR = false;
  let NOISE = null;
  const noise = () => NOISE || (NOISE = (() => { const n = 256, cv = document.createElement("canvas"); cv.width = cv.height = n;
    const g = cv.getContext("2d"), im = g.createImageData(n, n), r = K.rng(11);
    // two octaves of value noise: cells of 4 px and single pixels, so soil and grass read as grainy at any distance
    const cell = Array.from({ length: (n / 4) * (n / 4) }, () => r());
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) { const v = Math.round(255 * (0.6 * cell[(y >> 2) * (n / 4) + (x >> 2)] + 0.4 * r()));
      const i = (y * n + x) * 4; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; }
    g.putImageData(im, 0, 0); const tx = new T.CanvasTexture(cv); tx.wrapS = tx.wrapT = T.RepeatWrapping; tx.repeat.set(6, 6); return tx; })());
  const toon = (c, emissive, o = {}) => { const k = c + (emissive ? "e" : "") + (PBR ? "p" + (o.rough ?? "") + "/" + (o.bump ?? "") + "/" + (o.opacity ?? "") : "");
    if (!mats.has(k)) mats.set(k, emissive ? new T.MeshBasicMaterial({ color: new T.Color(c) })
      : PBR ? new T.MeshStandardMaterial(Object.assign({ color: new T.Color(c), roughness: o.rough ?? 0.92, metalness: 0 },
          o.bump ? { bumpMap: noise(), bumpScale: o.bump } : {},
          o.opacity != null ? { transparent: true, opacity: o.opacity, depthWrite: false } : {}))
      : new T.MeshToonMaterial({ color: new T.Color(c), gradientMap: gradient() })); return mats.get(k); };
  let INK_MAT = null;
  const inkMat = ink => INK_MAT || (INK_MAT = new T.MeshBasicMaterial({ color: new T.Color(ink), side: T.BackSide }));
  const OUT = 0.022;     // outline thickness, metres: an inverted hull, scaled per axis so the line is even on every face

  // ── glTF 2.0 binary (.glb) prop loader (MIT, zero external deps) ─────────────────────────────────────────────────
  const glbCache = new Map(), pending = [];
  S3.ready = () => Promise.all(pending);
  const GLB_COMP = { 5120: [Int8Array, 1], 5121: [Uint8Array, 1], 5122: [Int16Array, 2], 5123: [Uint16Array, 2], 5125: [Uint32Array, 4], 5126: [Float32Array, 4] };
  const GLB_SIZE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
  const GLB_GET = { 5120: "getInt8", 5121: "getUint8", 5122: "getInt16", 5123: "getUint16", 5125: "getUint32", 5126: "getFloat32" };

  function loadGlbBytes(url) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("GET", url, true);
      xhr.responseType = "arraybuffer";
      xhr.onload = () => (xhr.status === 0 || (xhr.status >= 200 && xhr.status < 300)) && xhr.response
        ? resolve(xhr.response) : reject(new Error("HTTP " + xhr.status));
      xhr.onerror = () => reject(new Error("network or file read error"));
      xhr.send();
    });
  }

  function parseGlb(buf) {
    if (!buf || buf.byteLength < 20) throw new Error("truncated glb");
    const dv = new DataView(buf);
    if (dv.getUint32(0, true) !== 0x46546c67 || dv.getUint32(4, true) !== 2) throw new Error("not glTF 2.0 binary");
    let off = 12, gltf = null, binOff = 0, binLen = 0;
    while (off + 8 <= buf.byteLength) {
      const clen = dv.getUint32(off, true), ctype = dv.getUint32(off + 4, true);
      if (ctype === 0x4e4f534a) gltf = JSON.parse(new TextDecoder("utf-8").decode(new Uint8Array(buf, off + 8, clen)));
      else if (ctype === 0x004e4942) { binOff = off + 8; binLen = clen; }
      off += 8 + clen;
    }
    if (!gltf) throw new Error("missing glTF JSON chunk");
    const readAcc = idx => {
      const acc = gltf.accessors[idx], bv = gltf.bufferViews[acc.bufferView];
      const [Ctor, bsz] = GLB_COMP[acc.componentType] || [], comps = GLB_SIZE[acc.type];
      if (!Ctor || !comps) throw new Error("unsupported accessor " + acc.type + "/" + acc.componentType);
      const start = binOff + (bv.byteOffset || 0) + (acc.byteOffset || 0);
      const elemBytes = comps * bsz, stride = bv.byteStride || elemBytes;
      if (start + (acc.count ? (acc.count - 1) * stride + elemBytes : 0) > binOff + binLen) throw new Error("accessor out of bounds");
      if (stride === elemBytes && start % bsz === 0) return new Ctor(buf.slice(start, start + acc.count * elemBytes));
      const out = new Ctor(acc.count * comps), get = GLB_GET[acc.componentType];
      for (let i = 0; i < acc.count; i++) {
        const base = start + i * stride;
        for (let k = 0; k < comps; k++) out[i * comps + k] = dv[get](base + k * bsz, true);
      }
      return out;
    };
    const parts = [], nodes = gltf.nodes || [], meshes = gltf.meshes || [], mats0 = gltf.materials || [];
    const roots = (gltf.scenes && gltf.scenes[gltf.scene || 0] && gltf.scenes[gltf.scene || 0].nodes) || (nodes.length ? [0] : []);
    const walk = (ni, parentMat) => {
      const n = nodes[ni]; if (!n) return;
      const lm = new T.Matrix4();
      if (n.matrix) lm.fromArray(n.matrix);
      else lm.compose(
        n.translation ? new T.Vector3(...n.translation) : new T.Vector3(),
        n.rotation ? new T.Quaternion(...n.rotation) : new T.Quaternion(),
        n.scale ? new T.Vector3(...n.scale) : new T.Vector3(1, 1, 1));
      const wm = parentMat.clone().multiply(lm);
      if (n.mesh != null && meshes[n.mesh]) {
        for (const p of meshes[n.mesh].primitives || []) {
          if (p.mode != null && p.mode !== 4) continue;
          const pos = p.attributes && p.attributes.POSITION != null ? readAcc(p.attributes.POSITION) : null;
          if (!pos) continue;
          const geo = new T.BufferGeometry();
          geo.setAttribute("position", new T.BufferAttribute(new Float32Array(pos), 3));
          if (p.attributes.NORMAL != null) geo.setAttribute("normal", new T.BufferAttribute(new Float32Array(readAcc(p.attributes.NORMAL)), 3));
          else geo.computeVertexNormals();
          if (p.indices != null) geo.setIndex(new T.BufferAttribute(readAcc(p.indices), 1));
          const m = p.material != null ? mats0[p.material] : null, matName = (m && m.name) || "";
          const f = m && m.pbrMetallicRoughness && m.pbrMetallicRoughness.baseColorFactor;
          const colorHex = f ? "#" + new T.Color().setRGB(f[0], f[1], f[2], T.LinearSRGBColorSpace).getHexString() : null;
          parts.push({ geo, matrix: wm, matName, colorHex });
        }
      }
      for (const ch of n.children || []) walk(ch, wm);
    };
    const ident = new T.Matrix4();
    for (const r of roots) walk(r, ident);
    return parts;
  }

  function loadGlb(url) {
    if (!glbCache.has(url)) glbCache.set(url, loadGlbBytes(url).then(parseGlb));
    return glbCache.get(url);
  }

  // Push each vertex along the averaged normal of coincident positions so sharp 90° edges keep closed ink seams.
  function makeOutlineGeo(srcGeo, width) {
    const g = srcGeo.clone();
    if (!g.getAttribute("normal")) g.computeVertexNormals();
    const pos = g.getAttribute("position"), norm = g.getAttribute("normal"), acc = new Map();
    for (let i = 0; i < pos.count; i++) {
      const k = Math.round(pos.getX(i) * 1e4) + "," + Math.round(pos.getY(i) * 1e4) + "," + Math.round(pos.getZ(i) * 1e4);
      let s = acc.get(k);
      if (!s) { s = [0, 0, 0]; acc.set(k, s); }
      s[0] += norm.getX(i); s[1] += norm.getY(i); s[2] += norm.getZ(i);
    }
    for (let i = 0; i < pos.count; i++) {
      const k = Math.round(pos.getX(i) * 1e4) + "," + Math.round(pos.getY(i) * 1e4) + "," + Math.round(pos.getZ(i) * 1e4);
      const s = acc.get(k), len = Math.hypot(s[0], s[1], s[2]);
      const nx = len > 1e-6 ? s[0] / len : norm.getX(i), ny = len > 1e-6 ? s[1] / len : norm.getY(i), nz = len > 1e-6 ? s[2] / len : norm.getZ(i);
      pos.setXYZ(i, pos.getX(i) + nx * width, pos.getY(i) + ny * width, pos.getZ(i) + nz * width);
    }
    pos.needsUpdate = true;
    return g;
  }

  // toon pieces are inked unless outline: false; PBR pieces only when they ask (outline: true or a thickness)
  const inked = P => PBR ? (P.outline === true || typeof P.outline === "number") : P.outline !== false;
  // a hip roof: eaves w x d at y = 0, a ridge along x at height h (a pyramid when d >= w)
  function hipRoof(w, h, d) {
    const r = Math.max(0, (w - d) / 2), v = [[-w / 2, 0, -d / 2], [w / 2, 0, -d / 2], [w / 2, 0, d / 2], [-w / 2, 0, d / 2], [-r, h, 0], [r, h, 0]];
    const f = [[3, 2, 5], [3, 5, 4], [1, 0, 4], [1, 4, 5], [0, 3, 4], [2, 1, 5]], a = [];
    f.forEach(t => t.forEach(i => a.push(...v[i])));
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.Float32BufferAttribute(a, 3)); g.computeVertexNormals(); return g;
  }

  // a set piece: {shape: box|cyl|cone|sphere|plane|disc|hiproof|rock|glb, at: [x, y, z] (base centre for box/cyl/cone/glb), size: [w, h, d]
  // (cyl/cone: [diameter, h]; sphere: [diameter]; plane: [w, h], disc: [diameter]), src|glb: "props/item.glb",
  // height|scale|colors: {matName: paletteKey|#hex}, rawOrigin: true, color: palette key or #hex,
  // rot: degrees about y (or [x, y, z]), outline: false|metres, glow: true (unlit, for lamps and screens), shadow: false,
  // sway: degrees (rocks gently about its base), spin: degrees a second about y, drift: [vx, vz] m/s with wrap: [min, max] on x}
  function piece(P, pal, ink, segId) {
    const at = P.at || [0, 0, 0], r = Array.isArray(P.rot) ? P.rot : [0, P.rot || 0, 0];
    if (P.shape === "glb" || P.glb) {
      const g = new T.Group(), src = P.src || P.glb;
      g.position.set(at[0], at[1] || 0, at[2] || 0);
      g.rotation.set(r[0] * D, r[1] * D, r[2] * D);
      g.userData = { P, base: g.rotation.clone(), at: at.slice() };
      const p = loadGlb(src).then(parts => {
        const holder = new T.Group(), scaler = new T.Group(), box = new T.Box3(), baked = [];
        for (const pt of parts) {
          const geo = pt.geo.clone().applyMatrix4(pt.matrix);
          geo.computeBoundingBox();
          if (geo.boundingBox) box.union(geo.boundingBox);
          baked.push({ geo, matName: pt.matName, colorHex: pt.colorHex });
        }
        if (box.isEmpty()) return;
        const bsz = box.getSize(new T.Vector3()), ctr = box.getCenter(new T.Vector3());
        if (!P.rawOrigin) holder.position.set(-ctr.x, -box.min.y, -ctr.z);
        let sc = [1, 1, 1];
        if (typeof P.height === "number" && bsz.y > 1e-6) sc = [P.height / bsz.y, P.height / bsz.y, P.height / bsz.y];
        else if (P.scale != null) sc = Array.isArray(P.scale) ? P.scale : [P.scale, P.scale, P.scale];
        else if (P.size != null) sc = Array.isArray(P.size)
          ? [bsz.x > 1e-6 ? P.size[0] / bsz.x : 1, bsz.y > 1e-6 ? P.size[1] / bsz.y : 1, bsz.z > 1e-6 ? P.size[2] / bsz.z : 1]
          : [P.size, P.size, P.size];
        scaler.scale.set(sc[0], sc[1], sc[2]);
        const avgSc = Math.max((Math.abs(sc[0]) + Math.abs(sc[1]) + Math.abs(sc[2])) / 3, 1e-3);
        const outW = (typeof P.outline === "number" ? P.outline : OUT) / avgSc;
        for (const pt of baked) {
          const ov = P.colors && pt.matName && P.colors[pt.matName];
          const raw = P.color || ov || pt.colorHex || pal.wall;
          const col = pal[raw] || raw;
          const mesh = new T.Mesh(pt.geo, toon(col, P.glow, P));
          mesh.castShadow = P.shadow !== false && !P.glow; mesh.receiveShadow = true;
          holder.add(mesh);
          if (inked(P)) holder.add(new T.Mesh(makeOutlineGeo(pt.geo, outW), inkMat(ink)));
        }
        scaler.add(holder); g.add(scaler);
      }).catch(err => {
        (window.STUDIO.warnings = window.STUDIO.warnings || []).push(`${segId || "set3d"}: set3d glb missing or unreadable: ${src} (${err && err.message || err})`);
      });
      pending.push(p);
      return g;
    }
    const col = pal[P.color] || P.color || pal.wall, sz = P.size || [1, 1, 1];
    let geo, scaleOut;
    switch (P.shape || "box") {
      case "cyl": geo = new T.CylinderGeometry(sz[0] / 2, (sz[2] || sz[0]) / 2, sz[1], 28); geo.translate(0, sz[1] / 2, 0);
        scaleOut = [(sz[0] + 2 * OUT) / sz[0], (sz[1] + 2 * OUT) / sz[1], (sz[0] + 2 * OUT) / sz[0]]; break;
      case "cone": geo = new T.ConeGeometry(sz[0] / 2, sz[1], 28); geo.translate(0, sz[1] / 2, 0);
        scaleOut = [(sz[0] + 2 * OUT) / sz[0], (sz[1] + 2 * OUT) / sz[1], (sz[0] + 2 * OUT) / sz[0]]; break;
      case "sphere": geo = new T.SphereGeometry(sz[0] / 2, 28, 18); geo.translate(0, sz[0] / 2, 0);
        scaleOut = Array(3).fill((sz[0] + 2 * OUT) / sz[0]); break;
      case "plane": geo = new T.PlaneGeometry(sz[0], sz[1]); geo.translate(0, sz[1] / 2, 0); scaleOut = null; break;
      case "disc": geo = new T.CircleGeometry(sz[0] / 2, 40); geo.rotateX(-Math.PI / 2); scaleOut = null; break;
      case "hiproof": geo = hipRoof(sz[0], sz[1], sz[2]); scaleOut = null; break;      // [w, h, d]: a ridge along x, eaves all round
      case "rock": geo = new T.IcosahedronGeometry(sz[0] / 2, 0); geo.translate(0, sz[0] / 2, 0); scaleOut = null; break;   // faceted, low poly
      default: geo = new T.BoxGeometry(sz[0], sz[1], sz[2]); geo.translate(0, sz[1] / 2, 0);
        scaleOut = [(sz[0] + 2 * OUT) / sz[0], (sz[1] + 2 * OUT) / sz[1], (sz[2] + 2 * OUT) / sz[2]];
    }
    const g = new T.Group(), mesh = new T.Mesh(geo, toon(col, P.glow, P));
    mesh.castShadow = P.shadow !== false && !P.glow; mesh.receiveShadow = true; g.add(mesh);
    if (scaleOut && inked(P)) { const o = new T.Mesh(geo, inkMat(ink)); o.scale.set(...scaleOut);
      o.position.y = -OUT * (P.shape === "sphere" ? 1 : 1); g.add(o); }
    g.position.set(at[0], at[1] || 0, at[2] || 0);
    g.rotation.set(r[0] * D, r[1] * D, r[2] * D);
    g.userData = { P, base: g.rotation.clone(), at: at.slice() };
    return g;
  }

  // ── preset sets, all from primitives. A segment's data.pieces add to (or with data.set: "none", replace) them ─────
  const books = (x, y, z, n, seed) => { const r = K.rng(seed), out = []; let bx = x;
    for (let i = 0; i < n; i++) { const w = 0.05 + r() * 0.04, h = 0.2 + r() * 0.1; out.push({ shape: "box", at: [bx + w / 2, y, z], size: [w, h, 0.18], color: ["book1", "book2", "book3"][i % 3] }); bx += w + 0.01; }
    return out; };
  S3.SETS = {
    room: () => [
      { shape: "box", at: [0, -0.1, 0], size: [12, 0.1, 9], color: "floor", outline: false },
      { shape: "box", at: [0, 0, -3.2], size: [12, 5, 0.2], color: "wall", outline: false },
      { shape: "box", at: [-4.6, 0, 0], size: [0.2, 5, 9], color: "wallAlt", outline: false },
      { shape: "box", at: [0, 0, -3.08], size: [12, 0.16, 0.06], color: "trim" },
      { shape: "box", at: [1.6, 1.2, -3.12], size: [1.9, 1.5, 0.08], color: "trim" },
      { shape: "plane", at: [1.6, 1.3, -3.07], size: [1.6, 1.3], color: "sky", glow: true, outline: false },
      { shape: "box", at: [1.6, 1.2, -3.06], size: [0.06, 1.5, 0.06], color: "trim" },
      { shape: "sphere", at: [1.2, 1.95, -3.2], size: [0.34], color: "cloud", glow: true, outline: false, drift: [0.06, 0], wrap: [0.8, 2.4], shadow: false },
      { shape: "disc", at: [0, 0.005, -0.4], size: [3.2], color: "rug", outline: false },
      { shape: "box", at: [-2.4, 0.72, -2.2], size: [1.8, 0.07, 0.8], color: "wood" },
      ...[[-3.2, -2.5], [-1.6, -2.5], [-3.2, -1.9], [-1.6, -1.9]].map(([x, z]) => ({ shape: "box", at: [x, 0, z], size: [0.07, 0.72, 0.07], color: "woodDark" })),
      { shape: "box", at: [-2.4, 0.79, -2.35], size: [0.6, 0.38, 0.04], color: "screen", glow: true },
      { shape: "box", at: [-2.4, 0.79, -2.32], size: [0.08, 0.02, 0.08], color: "metal" },
      { shape: "box", at: [3.4, 1.6, -3.0], size: [1.4, 0.05, 0.3], color: "wood" },
      ...books(2.8, 1.65, -3.0, 9, 3),
      { shape: "cyl", at: [-3.9, 0, -2.6], size: [0.42, 0.45], color: "pot" },
      { shape: "sphere", at: [-3.9, 0.4, -2.6], size: [0.75], color: "leaf", sway: 2 },
      { shape: "sphere", at: [-3.75, 0.85, -2.55], size: [0.45], color: "leafAlt", sway: 3 },
      { shape: "cyl", at: [4.3, 0, -2.4], size: [0.05, 1.5], color: "metal" },
      { shape: "cone", at: [4.3, 1.45, -2.4], size: [0.5, 0.35], color: "lamp", glow: true },
    ],
    street: () => [
      { shape: "box", at: [0, -0.1, 0], size: [30, 0.1, 14], color: "road", outline: false },
      { shape: "box", at: [0, 0, -3.0], size: [30, 0.14, 3], color: "floor" },
      ...Array.from({ length: 8 }, (_, i) => ({ shape: "box", at: [-13 + i * 3.6, 0.005, 1.0], size: [1.6, 0.01, 0.14], color: "line", outline: false, shadow: false })),
      ...[[-8, 5.5, "brick"], [-4.2, 7, "wall"], [-0.4, 4.5, "brickAlt"], [3.4, 6.2, "wallAlt"], [7.2, 5, "brick"], [11, 6.8, "wall"]].flatMap(([x, h, c], i) => [
        { shape: "box", at: [x, 0, -6], size: [3.6, h, 3], color: c },
        { shape: "box", at: [x, h, -6], size: [3.8, 0.25, 3.2], color: "roof" },
        ...Array.from({ length: Math.floor(h / 1.6) * 2 }, (_, k) => ({ shape: "box", at: [x - 0.8 + (k % 2) * 1.6, 1.0 + Math.floor(k / 2) * 1.6, -4.47], size: [0.8, 0.9, 0.06], color: (k + i) % 5 === 0 ? "lamp" : "glass", glow: (k + i) % 5 === 0 })),
      ]),
      ...[-6, 1.5, 9].map(x => ({ shape: "cyl", at: [x, 0.14, -1.8], size: [0.1, 3], color: "ink" })),
      ...[-6, 1.5, 9].map(x => ({ shape: "sphere", at: [x, 2.95, -1.8], size: [0.36], color: "lamp", glow: true })),
      { shape: "cyl", at: [-2.2, 0.14, -2.4], size: [0.24, 1.6], color: "woodDark" },
      { shape: "sphere", at: [-2.2, 1.4, -2.4], size: [1.5], color: "leaf", sway: 2 },
      { shape: "sphere", at: [-2.0, 2.3, -2.3], size: [0.9], color: "leafAlt", sway: 3 },
      ...[0, 1].map(k => ({ shape: "sphere", at: [-10 + k * 9, 9 + k, -14], size: [2.2 - k * 0.5], color: "cloud", glow: true, outline: false, shadow: false, drift: [0.25, 0], wrap: [-16, 16] })),
      // a car on the far lane, behind where the cast stands (z 0 to 1.5), so it never drives through anyone or the lens
      { shape: "box", at: [-12, 0.25, -0.75], size: [3.4, 0.9, 1.4], color: "car", drift: [1.8, 0], wrap: [-18, 18] },
      { shape: "box", at: [-12.2, 1.15, -0.75], size: [1.9, 0.6, 1.25], color: "glass", drift: [1.8, 0], wrap: [-18, 18] },
      ...[-13.1, -10.9].map(x => ({ shape: "cyl", at: [x, 0, 0.0], size: [0.62, 0.22], rot: [90, 0, 0], color: "ink", drift: [1.8, 0], wrap: [-18, 18] })),
    ],
    stage: () => [
      { shape: "box", at: [0, -0.1, 0], size: [14, 0.1, 10], color: "floor", outline: false },
      { shape: "box", at: [0, 0, -3.4], size: [14, 6, 0.2], color: "wall", outline: false },
      { shape: "disc", at: [0, 0.005, -0.3], size: [4.2], color: "floorAlt", outline: false },
    ],
    none: () => [],
  };

  // ── the yard (PBR): our own two-storey house behind a lawn, trees and shrubs. Built for the cutaway diorama, whose
  // soil block is the lawn in front of it (data.cutaway), so the preset has no ground of its own near the camera ─────
  S3.PALETTE_YARD = { skyTop: "#9fbfdc", skyHaze: "#e3e9ec", grass: "#5f8f3e", grassDark: "#4a7431", topsoil: "#4a3324",
    subsoil: "#8a6142", rim: "#2e2018", concrete: "#a9a8a2", water: "#7fb8d6", mud: "#6b5a3a", rebar: "#8a4a2a",
    siding: "#e8dcc4", sidingTrim: "#fbf6ea", roofTile: "#5a4a44", glassDark: "#5d7487", chimney: "#9c5b45", door: "#43515c",
    trunk: "#5a4030", leafY: "#4f8a38", leafY2: "#679c45", pebble: "#b9b2a6", vest: "#f08a24", hat: "#f2c230", shirtW: "#3b6ea8",
    pantsW: "#3a3a40", bootW: "#5a3d28", skinW: "#e2b48c", arrow: "#ffffff" };
  const treeAt = (x, z, s, seed) => { const r = K.rng(seed), out = [{ shape: "cyl", at: [x, 0, z], size: [0.28 * s, 2.2 * s], color: "trunk", rough: 0.9 }];
    for (let i = 0; i < 6; i++) out.push({ shape: "sphere", at: [x + (r() - 0.5) * 1.6 * s, (1.9 + r() * 1.3) * s, z + (r() - 0.5) * 1.2 * s],
      size: [(1.3 + r() * 0.6) * s], color: i % 2 ? "leafY" : "leafY2", bump: 0.03, sway: 0.6 });
    return out; };
  S3.SETS.yard = () => {
    const zH = -9, W = 10, Hh = 5.6, D2 = 6;    // the house: 10 m wide, two storeys, its back wall toward the horizon
    const win = (x, y) => [{ shape: "box", at: [x, y - 0.06, zH + D2 / 2], size: [1.15, 1.42, 0.08], color: "sidingTrim" },
                           { shape: "box", at: [x, y, zH + D2 / 2 + 0.03], size: [1.0, 1.3, 0.06], color: "glassDark", rough: 0.15 },
                           { shape: "box", at: [x, y + 0.6, zH + D2 / 2 + 0.07], size: [0.04, 0.1, 0.02], color: "sidingTrim", outline: false }];
    return [
      { shape: "box", at: [0, 0, zH], size: [W, Hh, D2], color: "siding", bump: 0.006 },
      { shape: "box", at: [0, 0, zH], size: [W + 0.1, 0.35, D2 + 0.1], color: "concrete", bump: 0.01 },
      { shape: "hiproof", at: [0, Hh, zH], size: [W + 0.8, 2.6, D2 + 0.8], color: "roofTile", bump: 0.02 },
      { shape: "box", at: [W / 2 - 1.8, Hh + 0.6, zH - 0.8], size: [0.7, 2.6, 0.7], color: "chimney", bump: 0.02 },
      ...[-3.4, -1.15, 1.15, 3.4].flatMap(x => win(x, 3.6)),
      ...win(-3.4, 1.0), ...win(3.4, 1.0),
      { shape: "box", at: [0, 0.35, zH + D2 / 2 + 0.03], size: [2.4, 2.2, 0.06], color: "glassDark", rough: 0.15 },
      { shape: "box", at: [0, 0.35, zH + D2 / 2], size: [2.6, 2.32, 0.05], color: "sidingTrim" },
      ...[-4.6, -3.5, -2.4, 2.4, 3.5, 4.6].map(x => ({ shape: "sphere", at: [x, 0, zH + D2 / 2 + 0.5], size: [0.9], color: "leafY", bump: 0.03 })),
      ...treeAt(-8.2, zH + 1, 1.25, 3), ...treeAt(8.6, zH + 2, 1.1, 5), ...treeAt(-15, zH - 6, 1.4, 7), ...treeAt(17, zH - 9, 1.5, 9),
      ...[[-26, -30, 9, 7], [24, -34, 11, 8], [0, -48, 14, 9]].map(([x, z, w, h]) => ({ shape: "box", at: [x, 0, z], size: [w, h, 7], color: "siding", bump: 0.006 })),
      ...[[-26, -30, 9, 7], [24, -34, 11, 8], [0, -48, 14, 9]].map(([x, z, w, h]) => ({ shape: "hiproof", at: [x, h, z], size: [w + 0.6, 2.4, 7.6], color: "roofTile" })),
    ];
  };

  // ── the cutaway: the lawn as a soil block cut open on one front plane (z = front), with a pit whose cross-section is
  // data.cutaway.profile, [[x, y], ...] from the left lip to the right lip (y <= 0, metres). Stages are keys
  // {at|t, dig?, water?, mud?, shell?, rebar?, crack?, leak?, rubble?, over?: seconds}: each channel eases from its last
  // value to the key's over `over` (default 0.8 s), so the whole build is a pure function of t ──────────────────────
  const CHANNELS = ["dig", "water", "mud", "shell", "rebar", "crack", "leak", "rubble"];
  // dig starts full (a pit already dug) unless a stage keys it, when it starts from untouched lawn
  const chanAt = (keys, ch, t) => { let v = ch === "dig" && !keys.some(k => k.dig != null) ? 1 : 0, from = v;
    for (const k of keys) { if (k[ch] == null) continue; if (t < k.t) break;
      const u = K.eio(K.prog(t, k.t, k.t + (k.over ?? 0.8))); from = v; v = K.lerp(from, +k[ch], u); }
    return v; };
  function clipBelow(poly, y) {          // the part of a closed polygon under the line y (Sutherland-Hodgman, one edge)
    const out = [];
    for (let i = 0; i < poly.length; i++) { const a = poly[i], b = poly[(i + 1) % poly.length], ain = a[1] <= y, bin = b[1] <= y;
      if (ain) out.push(a);
      if (ain !== bin) { const u = (y - a[1]) / (b[1] - a[1]); out.push([a[0] + (b[0] - a[0]) * u, y]); } }
    return out; }
  const shapeOf = pts => { const sh = new T.Shape(); pts.forEach((p, i) => i ? sh.lineTo(p[0], p[1]) : sh.moveTo(p[0], p[1])); sh.closePath(); return sh; };
  // a strip along a polyline on the plane z, w metres to its soil side (the right of travel, left to right)
  function strip(pts, w, z, frac = 1) {
    const segs = []; let L = 0; for (let i = 0; i + 1 < pts.length; i++) { const l = Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]); segs.push(l); L += l; }
    const a = [], stop = L * frac; let run = 0;
    for (let i = 0; i + 1 < pts.length && run < stop; i++) {
      const p = pts[i], q0 = pts[i + 1], u = Math.min(1, (stop - run) / segs[i]), q = [K.lerp(p[0], q0[0], u), K.lerp(p[1], q0[1], u)];
      run += segs[i]; const dx = q0[0] - p[0], dy = q0[1] - p[1], l = Math.hypot(dx, dy) || 1, n = [dy / l * w, -dx / l * w];
      const c = [[p[0], p[1]], [q[0], q[1]], [q[0] + n[0], q[1] + n[1]], [p[0] + n[0], p[1] + n[1]]];
      [[0, 1, 2], [0, 2, 3]].forEach(t => t.forEach(j => a.push(c[j][0], c[j][1], z))); }
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.Float32BufferAttribute(a, 3)); g.computeVertexNormals(); return g; }
  // the pit's inner surfaces: one quad per profile edge from the front plane back to zb, plus the back wall
  function pitWalls(prof, zf, zb) {
    const a = [];
    for (let i = 0; i + 1 < prof.length; i++) { const p = prof[i], q = prof[i + 1];
      const c = [[p[0], p[1], zf], [q[0], q[1], zf], [q[0], q[1], zb], [p[0], p[1], zb]];
      [[0, 2, 1], [0, 3, 2]].forEach(t => t.forEach(j => a.push(...c[j]))); }
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.Float32BufferAttribute(a, 3)); g.computeVertexNormals();
    const back = new T.ShapeGeometry(shapeOf(prof)); back.translate(0, 0, zb);
    return [g, back]; }
  S3.cutaway = (cfg, pal, sid) => {
    const W = cfg.width ?? 60, Dp = cfg.depth ?? 14, zf = cfg.front ?? 2, zBack = cfg.back ?? -60, zp = cfg.pitBack ?? -2.5;
    const prof0 = (cfg.profile || [[-3, 0], [-3, -1.2], [-0.5, -1.2], [2, -2.4], [3, -2.4], [3, 0]]).map(p => [p[0], Math.min(0, p[1])]);
    const x0 = prof0[0][0], x1 = prof0[prof0.length - 1][0], minY = Math.min(...prof0.map(p => p[1]));
    const keys = (cfg.stages || []).filter(k => k.t != null).sort((a, b) => a.t - b.t);
    const root = new T.Group(), dyn = new T.Group(); root.add(dyn);
    const M = (c, o) => toon(pal[c] || c, false, Object.assign({ rough: 0.95 }, o || {}));
    const two = m => { const c = m.clone(); c.side = T.DoubleSide; return c; };   // strips are wound either way
    // the lawn around the pit: left, right and behind it, to the horizon
    const lawn = (xa, xb, za, zb2) => { const g = new T.PlaneGeometry(xb - xa, za - zb2); g.rotateX(-Math.PI / 2); g.translate((xa + xb) / 2, 0, (za + zb2) / 2);
      const m = new T.Mesh(g, M("grass", { bump: 0.05 })); m.receiveShadow = true; root.add(m); };
    lawn(-W / 2, x0, zf, zBack); lawn(x1, W / 2, zf, zBack); lawn(x0, x1, zp, zBack);
    // grass blades along the cut lip, so the edge reads as turf, not a painted plane
    const rr = K.rng(17), blades = new T.Group();
    for (let i = 0; i < 260; i++) { const x = -W / 4 + rr() * W / 2; if (x > x0 - 0.05 && x < x1 + 0.05) continue;
      const b = new T.Mesh(new T.ConeGeometry(0.02, 0.12 + rr() * 0.1, 3), M("grassDark")); b.position.set(x, 0.06, zf - rr() * 0.25); b.rotation.z = (rr() - 0.5) * 0.5; blades.add(b); }
    root.add(blades);
    let built = null;
    const build = dig => {
      dyn.clear();
      const prof = prof0.map(p => [p[0], p[1] * dig]);
      // the front cut face: the block's rectangle with the pit taken out of its top edge
      const face = dig > 0.005 ? [[-W / 2, 0], ...prof, [W / 2, 0], [W / 2, -Dp], [-W / 2, -Dp]] : [[-W / 2, 0], [W / 2, 0], [W / 2, -Dp], [-W / 2, -Dp]];
      const fm = new T.Mesh(new T.ShapeGeometry(shapeOf(face)), M("subsoil", { bump: 0.6 })); fm.position.z = zf; fm.receiveShadow = true; dyn.add(fm);
      // the dark topsoil band under the turf on each side of the pit, and pebbles in the subsoil
      [[-W / 2, x0], [x1, W / 2]].forEach(([a, b]) => { const g = new T.PlaneGeometry(b - a, 0.38); g.translate((a + b) / 2, -0.19, zf + 0.002); dyn.add(new T.Mesh(g, M("topsoil", { bump: 0.05 }))); });
      if (dig <= 0.005) { const g = new T.PlaneGeometry(x1 - x0, 0.38); g.translate((x0 + x1) / 2, -0.19, zf + 0.002); dyn.add(new T.Mesh(g, M("topsoil", { bump: 0.05 })));
        const top = new T.PlaneGeometry(x1 - x0, zf - zp); top.rotateX(-Math.PI / 2); top.translate((x0 + x1) / 2, 0, (zf + zp) / 2); const tm = new T.Mesh(top, M("grass", { bump: 0.05 })); tm.receiveShadow = true; dyn.add(tm); }
      const pr = K.rng(23);
      for (let i = 0; i < 70; i++) { const x = -W / 5 + pr() * W * 0.4, y = -0.5 - pr() * (Dp - 0.7);
        if (dig > 0.005 && x > x0 - 0.1 && x < x1 + 0.1 && y > minY * dig - 0.15) continue;
        const d = new T.Mesh(new T.CircleGeometry(0.025 + pr() * 0.04, 6), M("pebble")); d.position.set(x, y, zf + 0.004); dyn.add(d); }
      if (dig > 0.005) {
        const [walls, back] = pitWalls(prof, zf, zp), wm = M("topsoil", { bump: 0.6 }).clone(); wm.side = T.DoubleSide;
        const w1 = new T.Mesh(walls, wm), w2 = new T.Mesh(back, wm); w1.receiveShadow = w2.receiveShadow = true; dyn.add(w1, w2);
        const rim = new T.Mesh(strip(prof, cfg.rim ?? 0.12, zf + 0.006), two(M("rim"))); dyn.add(rim);
        built = { prof, walls: wm };
      } else built = { prof, walls: null };
    };
    // stage pieces that come and go: the shell band and its colour on the walls, the rebar cage, cracks, leaks, water
    const shellM = two(M("concrete", { bump: 0.4 })), shellG = new T.Group(), rebarG = new T.Group(), crackG = new T.Group(), leakG = new T.Group();
    const waterM = new T.MeshStandardMaterial({ color: new T.Color(pal.water), roughness: 0.12, metalness: 0, transparent: true, opacity: 0.62, depthWrite: false });
    let waterMesh = null; root.add(shellG, rebarG, crackG, leakG);
    const soilC = new T.Color(pal.topsoil), concC = new T.Color(pal.concrete), clearC = new T.Color(pal.water), mudC = new T.Color(pal.mud);
    let lastDig = -1, lastShell = -1, lastRebar = -1, lastWater = -1;
    return { group: root, stage: t => CHANNELS.filter(c => chanAt(keys, c, t) > 0.5).join(" ") || "none", draw: t => {
      const v = {}; CHANNELS.forEach(c => v[c] = chanAt(keys, c, t));
      const dig = Math.round(v.dig * 50) / 50;
      if (dig !== lastDig) { build(dig); lastDig = dig; lastShell = lastRebar = lastWater = -1; }
      const prof = built.prof, deep = Math.min(...prof.map(p => p[1]));
      if (built.walls) built.walls.color.copy(soilC).lerp(concC, Math.min(1, v.shell * 1.4));
      const sh = Math.round(v.shell * 40) / 40;
      if (sh !== lastShell) { shellG.clear(); if (sh > 0 && built.walls) shellG.add(new T.Mesh(strip(prof, -(cfg.shellT ?? 0.18), zf + 0.008, sh), shellM)); lastShell = sh; }
      const rb = Math.round(v.rebar * 40) / 40;
      if (rb !== lastRebar) { rebarG.clear(); lastRebar = rb;
        if (rb > 0 && built.walls) { const bars = [], step = cfg.rebarStep ?? 0.35, rad = 0.03, m = M("rebar", { rough: 0.6 });
          for (let i = 0; i + 1 < prof.length; i++) { const p = prof[i], q = prof[i + 1], l = Math.hypot(q[0] - p[0], q[1] - p[1]), n = Math.max(1, Math.round(l / step));
            const dx = q[0] - p[0], dy = q[1] - p[1], nx = -dy / (l || 1) * 0.06, ny = dx / (l || 1) * 0.06;    // a hand's width off the soil
            for (let j = 0; j <= n; j++) { const x = p[0] + dx * j / n + nx, y = p[1] + dy * j / n + ny;         // bars running back from the cut
              bars.push(new T.Mesh(new T.BoxGeometry(rad, rad, zf - zp), m).translateX(x).translateY(y).translateZ((zf + zp) / 2)); }
            for (let z = zp + step / 2; z < zf; z += step) { const b = new T.Mesh(new T.BoxGeometry(l, rad, rad), m);   // bars along the profile
              b.position.set((p[0] + q[0]) / 2 + nx, (p[1] + q[1]) / 2 + ny, z); b.rotation.z = Math.atan2(dy, dx); bars.push(b); } }
          bars.slice(0, Math.ceil(bars.length * rb)).forEach(b => { b.castShadow = true; rebarG.add(b); }); } }
      // water: the pit's section under the level, extruded back to the pit's back wall
      const wl = Math.round(v.water * 100) / 100;
      if (wl !== lastWater) { if (waterMesh) { root.remove(waterMesh); waterMesh.geometry.dispose(); waterMesh = null; } lastWater = wl;
        if (wl > 0.01 && built.walls) { const y = deep + (0 - deep) * wl * 0.94, inset = v.shell > 0.5 ? (cfg.shellT ?? 0.18) * 0.5 : 0;
          const ins = inset + 0.03, poly = clipBelow(prof.map(p => [p[0] + (p[0] < (x0 + x1) / 2 ? ins : -ins), Math.min(0, p[1] + ins)]), y);
          if (poly.length > 2) { const g = new T.ExtrudeGeometry(shapeOf(poly), { depth: zf - zp - 0.02, bevelEnabled: false }); g.translate(0, 0, zp + 0.01);
            waterMesh = new T.Mesh(g, waterM); waterMesh.renderOrder = 5; root.add(waterMesh); } } }
      waterM.color.copy(clearC).lerp(mudC, v.mud); waterM.opacity = K.lerp(0.62, 0.9, v.mud);
      // cracks on the back wall: dark jagged runs that grow with `crack`; leaks: drops pushed out through them into the soil
      crackG.clear(); leakG.clear();
      if (v.crack > 0.01 && built.walls) { const cr = K.rng(31), m = M("rim");
        for (let c = 0; c < 3; c++) { let x = K.lerp(x0, x1, 0.25 + c * 0.25), y = deep * (0.35 + cr() * 0.3); const n = Math.ceil(7 * v.crack);
          for (let i = 0; i < n; i++) { const nx = x + 0.18 + cr() * 0.12, ny = y + (cr() - 0.5) * 0.18, l = Math.hypot(nx - x, ny - y);
            const b = new T.Mesh(new T.BoxGeometry(l, 0.035, 0.01), m); b.position.set((x + nx) / 2, (y + ny) / 2, zp + 0.02); b.rotation.z = Math.atan2(ny - y, nx - x); crackG.add(b); x = nx; y = ny; } } }
      if (v.leak > 0.01 && built.walls) { const m = toon(pal.water, false, { rough: 0.1 });
        for (let i = 0; i < 10; i++) { const ph = ((t * 0.7 + i / 10) % 1), y = deep * (0.3 + (i % 4) * 0.12);
          const d = new T.Mesh(new T.SphereGeometry(0.06, 10, 8), m); d.position.set(x1 + 0.1 + ph * 1.2, y - ph * ph * 0.4, zf + 0.02); d.scale.setScalar(v.leak * (1 - ph * 0.5)); leakG.add(d); } }
      return v;
    } };
  };

  // ── workers (PBR): a small hard-hat figure from primitives, our own. {id, at: [x, y, z], face: degrees about y,
  // keys: [{at|t, to?: [x, y, z], walk?: s, act?: "stand"|"dig"|"spray"|"tie", face?}]}. Acts loop while held ────────
  function worker(pal) {
    const g = new T.Group(), M = c => toon(pal[c], false, { rough: 0.8 }), part = (geo, c, x, y, z) => { const m = new T.Mesh(geo, M(c)); m.position.set(x, y, z); m.castShadow = true; return m; };
    const legL = new T.Group(), legR = new T.Group(), armL = new T.Group(), armR = new T.Group(), body = new T.Group();
    legL.add(part(new T.CapsuleGeometry(0.075, 0.42, 4, 10), "pantsW", 0, -0.29, 0), part(new T.BoxGeometry(0.13, 0.08, 0.22), "bootW", 0, -0.58, 0.04));
    legR.add(legL.children.map(c => c.clone())[0], legL.children[1].clone()); legL.position.set(-0.1, 0.62, 0); legR.position.set(0.1, 0.62, 0);
    body.add(part(new T.CapsuleGeometry(0.17, 0.34, 4, 12), "shirtW", 0, 0.92, 0), part(new T.CylinderGeometry(0.185, 0.18, 0.36, 14), "vest", 0, 0.94, 0),
      part(new T.CylinderGeometry(0.187, 0.187, 0.04, 14), "sidingTrim", 0, 0.9, 0), part(new T.SphereGeometry(0.15, 16, 12), "skinW", 0, 1.33, 0),
      part(new T.SphereGeometry(0.165, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2), "hat", 0, 1.37, 0), part(new T.CylinderGeometry(0.2, 0.2, 0.025, 18), "hat", 0, 1.37, 0.02));
    [armL, armR].forEach((a, i) => { a.add(part(new T.CapsuleGeometry(0.055, 0.36, 4, 10), "shirtW", 0, -0.22, 0), part(new T.SphereGeometry(0.06, 10, 8), "skinW", 0, -0.46, 0)); a.position.set(i ? 0.23 : -0.23, 1.14, 0); });
    const tool = part(new T.CylinderGeometry(0.018, 0.018, 0.9, 8), "trunk", 0, -0.5, 0.25); tool.rotation.x = 0.6; armR.add(tool);
    g.add(legL, legR, body, armL, armR); g.userData = { legL, legR, armL, armR, body, tool };
    return g;
  }
  const actPose = (w, act, t) => { const u = w.userData, s = Math.sin(t * 6), z = (o, v) => { o.rotation.x = v; };
    z(u.legL, 0); z(u.legR, 0); z(u.armL, 0); z(u.armR, 0); u.body.rotation.x = 0; u.tool.visible = act === "dig";
    if (act === "dig") { z(u.armR, -0.9 + s * 0.7); z(u.armL, -0.7 + s * 0.6); u.body.rotation.x = 0.25 + s * 0.12; }
    else if (act === "spray") { z(u.armR, -1.2 + s * 0.08); z(u.armL, -1.1 + s * 0.08); }
    else if (act === "tie") { u.body.rotation.x = 0.5; z(u.armR, -1.0 + s * 0.3); z(u.armL, -1.0 - s * 0.3); z(u.legL, -0.5); z(u.legR, -0.5); }
    else if (act === "walk") { z(u.legL, s * 0.5); z(u.legR, -s * 0.5); z(u.armL, -s * 0.4); z(u.armR, s * 0.4); } };

  // ── force arrows (PBR): {at|t, until?: phrase|t, for?: seconds, from: [x, y, z], to: [x, y, z]}; they grow out in
  // 0.25 s and shrink away in 0.2 s. Callouts: {at|t, for?: seconds, text, y?: 0.27} drawn in 2D over the render ─────
  function arrowMesh(pal) { const m = new T.MeshStandardMaterial({ color: new T.Color(pal.arrow), roughness: 0.4, emissive: new T.Color(pal.arrow), emissiveIntensity: 0.35 });
    const g = new T.Group(), shaft = new T.Mesh(new T.CylinderGeometry(0.06, 0.06, 1, 12), m), head = new T.Mesh(new T.ConeGeometry(0.16, 0.34, 16), m);
    shaft.castShadow = head.castShadow = true; g.add(shaft, head); g.userData = { shaft, head }; g.renderOrder = 6; return g; }

  // ── camera: keys {t, pos: [x,y,z], look: [x,y,z], fov?, cut?: true, move?: seconds} or a named shot on a cast member
  // {t, shot: "wide"|"med"|"close"|"low"|"high"|"over", on: "<cast id>", side?: -1|1}. Between keys the camera eases
  // over `move` (0.8 s); a key with cut: true jumps. Over every hold the camera drifts on (a slow dolly toward what it
  // looks at plus a small sideways truck, data.drift metres a second, 0.06 by default), so the picture never freezes ──
  // [sideways offset, camera height, distance, look height] per shot, in metres from what it frames
  const SHOTS = { wide: [0, 1.6, 6.8, 1.0], med: [0.4, 1.45, 4.2, 1.15], close: [0.3, 1.5, 2.7, 1.42], low: [0.9, 0.3, 3.0, 1.55],
                  high: [0.3, 3.8, 4.8, 0.8], over: [-0.9, 1.6, 2.8, 1.35] };
  function camKey(k, cast, fov0 = 35) {
    if (!k.shot) return { pos: new T.Vector3(...(k.pos || [0, 1.7, 7])), look: new T.Vector3(...(k.look || [0, 1.1, 0])), fov: k.fov || fov0 };
    // "on": one cast id, a list of them, or none (the whole cast): the shot frames their centre
    const ids = k.on == null ? Object.keys(cast) : [].concat(k.on), cs = ids.map(i => cast[i]).filter(Boolean);
    const at = cs.length ? cs.reduce((a, c) => a.add(c.posAt(k.t)), new T.Vector3()).multiplyScalar(1 / cs.length) : new T.Vector3();
    const s = SHOTS[k.shot] || SHOTS.med, side = k.side || 1;
    return { pos: new T.Vector3(at.x + s[0] * side, s[1], at.z + s[2]), look: new T.Vector3(at.x, s[3], at.z), fov: k.fov || fov0 };
  }

  // ── build one set3d segment ─────────────────────────────────────────────────────────────────────────────────────
  // data: {set?: "room"|"street"|"stage"|"none", pieces?: [...], palette?: {...}, light?: {az, el, warm},
  //        cast: [{id, look: "ada"|{...}, at: [x, z], face: "right"|"left", back?: true, talks?: true, keys: [{at|t, pose?,
  //        to?: [x, z], walk?: seconds, face?}]}], camera: [...], drift?: 0.06}
  S3.build = (s, opts = {}) => {
    const d = s.data || {}; PBR = d.render === "pbr";
    const pal = Object.assign({}, S3.PALETTE, PBR ? S3.PALETTE_YARD : {}, opts.palette || {}, d.palette || {}), ink = pal.ink;
    const scene = new T.Scene(); scene.background = new T.Color(pal.sky);
    const L = d.light || {}, az = (L.az ?? (PBR ? 28 : 35)) * D, el = (L.el ?? (PBR ? 48 : 50)) * D, reach = PBR ? 18 : 9;
    if (PBR) {        // a hazy sky from blue overhead to pale at the horizon, and fog that fades the far houses into it
      const cv = document.createElement("canvas"); cv.width = 2; cv.height = 256; const g = cv.getContext("2d"), gr = g.createLinearGradient(0, 0, 0, 256);
      gr.addColorStop(0, pal.skyTop); gr.addColorStop(0.62, pal.skyHaze); gr.addColorStop(1, pal.skyHaze); g.fillStyle = gr; g.fillRect(0, 0, 2, 256);
      const tx = new T.CanvasTexture(cv); tx.colorSpace = T.SRGBColorSpace; scene.background = tx;
      scene.fog = new T.Fog(new T.Color(pal.skyHaze), d.fogNear ?? 30, d.fogFar ?? 110);
      scene.add(new T.HemisphereLight(new T.Color(pal.skyTop), new T.Color(pal.grassDark), 1.1));
    } else scene.add(new T.HemisphereLight(0xffffff, new T.Color(pal.floor).multiplyScalar(0.6), 1.25));
    const sun = new T.DirectionalLight(new T.Color(L.warm || (PBR ? "#fff6e8" : "#fff1dc")), PBR ? 2.6 : 2.2);
    sun.position.set(Math.sin(az) * Math.cos(el) * (reach + 8), Math.sin(el) * (reach + 8), Math.cos(az) * Math.cos(el) * (reach + 8));
    sun.castShadow = true; sun.shadow.mapSize.set(PBR ? 4096 : 2048, PBR ? 4096 : 2048); sun.shadow.bias = PBR ? -0.0004 : -0.0006; sun.shadow.radius = 3;
    Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 0.5, far: reach * 5 }); scene.add(sun);
    const pieces = [...(S3.SETS[d.set || "room"] || S3.SETS.room)(), ...(d.pieces || [])].map(P => { const g = piece(P, pal, ink, s.id); scene.add(g); return g; });
    const cut = d.cutaway ? S3.cutaway(d.cutaway, pal, s.id) : null; if (cut) scene.add(cut.group);
    const workers = (d.workers || []).map(w => { const g = worker(pal); scene.add(g);
      const keys = (w.keys || []).filter(k => k.t != null).sort((a, b) => a.t - b.t); return { w, g, keys }; });
    const arrows = (d.arrows || []).filter(a => a.t != null).map(a => { const g = arrowMesh(pal); g.visible = false; scene.add(g); return { a, g }; });
    // the cast: a canvas per cutout, redrawn each frame from its pose (cheap at 512 x 768), on a plane that turns about y
    // to face the camera (the paper always faces the lens, as in a model set shot with cutouts)
    const cast = {};
    (d.cast || []).forEach((c, i) => {
      const look = typeof c.look === "object" ? Object.assign({}, S3.LOOKS.ada, c.look) : (S3.LOOKS[c.look] || Object.values(S3.LOOKS)[i % 5]);
      const cv = document.createElement("canvas"); cv.width = CW * S3.RES; cv.height = CH * S3.RES;
      const tex = new T.CanvasTexture(cv); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 4;
      const mat = new T.MeshBasicMaterial({ map: tex, transparent: true, alphaTest: 0.5, side: T.DoubleSide });
      const geo = new T.PlaneGeometry(PLANE_W, PLANE_H); geo.translate(0, PLANE_H / 2 - (CH - GROUND) / CH * PLANE_H, 0);
      const mesh = new T.Mesh(geo, mat); mesh.castShadow = true;
      mesh.customDepthMaterial = new T.MeshDepthMaterial({ depthPacking: T.RGBADepthPacking, map: tex, alphaTest: 0.5 });
      const blobS = new T.Mesh(new T.CircleGeometry(0.42, 32), new T.MeshBasicMaterial({ color: new T.Color(ink), transparent: true, opacity: 0.22, depthWrite: false }));
      blobS.rotation.x = -Math.PI / 2; blobS.scale.set(1, 0.45, 1); blobS.position.y = 0.006;
      const g = new T.Group(); g.add(mesh); g.add(blobS); scene.add(g);
      const keys = (c.keys || []).map(k => Object.assign({}, k, { t: k.t ?? s.t0 })).sort((a, b) => a.t - b.t);
      const poseKeys = [[s.t0 - 1, c.pose || "stand"], ...keys.filter(k => k.pose).map(k => [k.t - 0.05, k.pose])];
      // walks: a key with `to` walks there from where the figure stands, over `walk` s (default: 1.4 m/s)
      const legs = []; let here = c.at || [0, 0];
      keys.filter(k => k.to).forEach(k => { const dist = Math.hypot(k.to[0] - here[0], k.to[1] - here[1]), dur = k.walk || Math.max(0.6, dist / 1.4);
        legs.push({ a: k.t, b: k.t + dur, from: here, to: k.to }); here = k.to; });
      const posAt = t => { let p = c.at || [0, 0];
        for (const l of legs) { if (t >= l.b) p = l.to; else if (t > l.a) { const u = K.eio(K.prog(t, l.a, l.b)); p = [K.lerp(l.from[0], l.to[0], u), K.lerp(l.from[1], l.to[1], u)]; } }
        return new T.Vector3(p[0], 0, p[1]); };
      const faceAt = t => { let f = c.face === "left" ? -1 : 1;
        for (const l of legs) if (t > l.a && Math.abs(l.to[0] - l.from[0]) > 0.05) f = l.to[0] > l.from[0] ? 1 : -1;
        for (const k of keys) if (k.face && t >= k.t) f = k.face === "left" ? -1 : 1;
        return f; };
      cast[c.id || "c" + i] = { c, look, cv, ctx: cv.getContext("2d"), tex, mesh, g, blobS, keys, poseKeys, legs, posAt, faceAt, seed: i * 3 + 1, last: "" };
    });
    const camera = new T.PerspectiveCamera(35, opts.W / opts.H, 0.1, 200);
    const cams = (d.camera && d.camera.length ? d.camera : [{ shot: "wide" }, { t: s.t0 + (s.t1 - s.t0) * 0.5, shot: "med" }])
      .map(k => Object.assign({}, k, { t: k.t ?? s.t0 })).sort((a, b) => a.t - b.t);
    // a vertical frame (a Short) keeps a shot's width: the same 16:9 framing needs a wider vertical angle (35° -> 87°
    // would distort), so 9:16 takes 58° and the shot's subject fills the middle of the frame
    const fov0 = opts.H > opts.W ? 58 : 35;
    // a pose name F.POSES lacks would silently stand still: say so in the page's warnings, which check prints
    (d.cast || []).forEach(c => [c.pose, ...(c.keys || []).map(k => k.pose)].forEach(p => {
      if (typeof p === "string" && !F.POSES[p]) (window.STUDIO.warnings = window.STUDIO.warnings || []).push(`${s.id}: set3d pose "${p}" is not a figure.js pose (${Object.keys(F.POSES).join(", ")})`); }));
    cams.forEach(k => [].concat(k.on ?? []).forEach(id => { if (!cast[id]) (window.STUDIO.warnings = window.STUDIO.warnings || []).push(`${s.id}: set3d camera "on" names "${id}", who is not in the cast (${Object.keys(cast).join(", ")})`); }));
    if (!S3.SETS[d.set || "room"]) (window.STUDIO.warnings = window.STUDIO.warnings || []).push(`${s.id}: set3d set "${d.set}" is not one of ${Object.keys(S3.SETS).join(", ")}`);
    return { s, d, scene, camera, pieces, cast, cams, pal, fov0, drift: d.drift ?? 0.06, pbr: PBR, cut, workers, arrows, callouts: (d.callouts || []).filter(c => c.t != null) };
  };

  function cameraAt(sc, t) {
    const ks = sc.cams; let i = 0;
    while (i + 1 < ks.length && t >= ks[i + 1].t) i++;
    const cur = camKey(ks[i], sc.cast, sc.fov0), prev = i > 0 ? camKey(ks[i - 1], sc.cast, sc.fov0) : cur;
    const mv = ks[i].cut || i === 0 ? 0 : (ks[i].move ?? 0.8), u = mv ? K.eio(K.prog(t, ks[i].t, ks[i].t + mv)) : 1;
    const pos = prev.pos.clone().lerp(cur.pos, u), look = prev.look.clone().lerp(cur.look, u), fov = K.lerp(prev.fov, cur.fov, u);
    // the drift: on from this key's start, a dolly toward the look point and a slow sideways truck
    const held = t - ks[i].t, v = look.clone().sub(pos), dist = v.length(); v.normalize();
    const side = new T.Vector3(-v.z, 0, v.x).normalize(), dir2 = i % 2 ? -1 : 1;
    pos.addScaledVector(v, Math.min(dist * 0.25, sc.drift * held)).addScaledVector(side, dir2 * sc.drift * 0.6 * held);
    return { pos, look, fov };
  }

  let R = null;
  S3.renderer = (W, H) => {
    if (!R) { R = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
      R.setPixelRatio(1); R.shadowMap.enabled = true; R.shadowMap.type = T.PCFSoftShadowMap; R.outputColorSpace = T.SRGBColorSpace; }
    if (R.domElement.width !== W || R.domElement.height !== H) R.setSize(W, H, false);
    return R;
  };

  // pose everything at t and render into ctx2d (the segment's own canvas); returns the cast's screen boxes for the
  // pace probe and the camera's screen anchor
  S3.draw = (sc, t, out, W, H, words) => {
    const { scene, camera } = sc;
    sc.pieces.forEach(g => { const P = g.userData.P;
      if (P.sway) g.rotation.z = g.userData.base.z + Math.sin(t * 1.3 + g.userData.at[0]) * P.sway * D;
      if (P.spin) g.rotation.y = g.userData.base.y + t * P.spin * D;
      if (P.drift) { const w = P.wrap || [-15, 15], span = w[1] - w[0]; let x = g.userData.at[0] + P.drift[0] * t;
        x = w[0] + ((((x - w[0]) % span) + span) % span); g.position.x = x; g.position.z = g.userData.at[2] + (P.drift[1] || 0) * t; } });
    const cam = cameraAt(sc, t);
    camera.position.copy(cam.pos); camera.lookAt(cam.look); if (camera.fov !== cam.fov) { camera.fov = cam.fov; camera.updateProjectionMatrix(); }
    const boxes = [];
    Object.values(sc.cast).forEach(m => {
      const p0 = F.at(t, m.poseKeys, { anticipate: true });
      let pose = F.idle(t, m.seed, p0);
      for (const l of m.legs) pose = F.stride(t, l.a, l.b, pose);
      const f = m.faceAt(t);
      let talk = 0;
      if (m.c.talks && words) for (const w of words) if (t >= w[1] && t <= w[2]) { talk = 0.25 + 0.45 * Math.abs(Math.sin((t - w[1]) * 18)); break; }
      S3.drawCutout(m.ctx, m.look, pose, f, { back: m.c.back, talk, ink: sc.pal.ink, paper: sc.pal.paper });
      m.tex.needsUpdate = true;
      const at = m.posAt(t); m.g.position.copy(at);
      m.mesh.rotation.y = Math.atan2(camera.position.x - at.x, camera.position.z - at.z);
      // screen box for the pace probe: the projected crown and sole
      const top = at.clone().setY(S3.FIG_H).project(camera), bot = at.clone().project(camera);
      const h = (top.y - bot.y) / 2 * H, cx = (bot.x + 1) / 2 * W, cy = (1 - top.y) / 2 * H;
      let key = "stand"; for (const pk of m.poseKeys) if (t >= pk[0]) key = typeof pk[1] === "string" ? pk[1] : "pose";
      boxes.push({ id: m.c.id, x: cx - h * 0.3, y: cy, w: h * 0.6, h, cls: key + (f < 0 ? " l" : " r") });
    });
    if (sc.cut) sc.cut.draw(t);
    sc.workers.forEach(({ w, g, keys }) => {         // where each worker stands, which way it faces and what it does
      let p = w.at || [0, 0, 0], face = w.face ?? 0, act = w.act || "stand", from = p;
      for (const k of keys) { if (t < k.t) break;
        if (k.to) { const dur = k.walk ?? Math.max(0.5, Math.hypot(k.to[0] - from[0], k.to[2] - from[2]) / 1.3), u = K.eio(K.prog(t, k.t, k.t + dur));
          p = [K.lerp(from[0], k.to[0], u), K.lerp(from[1], k.to[1], u), K.lerp(from[2], k.to[2], u)];
          if (u < 1) { act = "walk"; face = Math.atan2(k.to[0] - from[0], k.to[2] - from[2]) / D; } from = u >= 1 ? k.to : from; }
        if (k.act && (!k.to || t >= k.t + (k.walk ?? 0))) act = k.act; if (k.face != null) face = k.face; }
      g.position.set(p[0], p[1], p[2]); g.rotation.y = face * D; actPose(g, act, t);
      const top = new T.Vector3(p[0], p[1] + 1.8, p[2]).project(camera), bot = new T.Vector3(p[0], p[1], p[2]).project(camera);
      const h = (top.y - bot.y) / 2 * H;
      boxes.push({ id: "worker" + sc.workers.indexOf(sc.workers.find(x => x.g === g)), x: (bot.x + 1) / 2 * W - h * 0.25, y: (1 - top.y) / 2 * H, w: h * 0.5, h, cls: act }); });
    sc.arrows.forEach(({ a, g }) => {
      const end = a.until_t ?? (a.t + (a.for ?? 2.5)), grow = K.eout(K.prog(t, a.t, a.t + 0.25)) * (1 - K.ein(K.prog(t, end - 0.2, end)));
      g.visible = grow > 0.01; if (!g.visible) return;
      const f = new T.Vector3(...a.from), to = new T.Vector3(...a.to), v = to.clone().sub(f), L = v.length() * grow;
      g.position.copy(f); g.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), v.clone().normalize());
      g.userData.shaft.scale.y = Math.max(0.01, L - 0.3); g.userData.shaft.position.y = Math.max(0.01, L - 0.3) / 2; g.userData.head.position.y = Math.max(0.17, L - 0.15);
      const p0 = f.clone().project(camera), p1 = f.clone().addScaledVector(v, grow).project(camera);
      const xs = [p0.x, p1.x].map(x => (x + 1) / 2 * W), ys = [p0.y, p1.y].map(y => (1 - y) / 2 * H);
      boxes.push({ id: "arrow" + sc.arrows.findIndex(x => x.g === g), x: Math.min(...xs), y: Math.min(...ys) - 8, w: Math.abs(xs[1] - xs[0]) + 16, h: Math.abs(ys[1] - ys[0]) + 16, cls: "arrow" }); });
    // the cutaway's stage (dig, water, shell, rebar…) as one proxy box per stage, so check's probes see each turnover
    // enter as something new even when nobody moves
    if (sc.cut && sc.cut.stage) { const st = sc.cut.stage(t); boxes.push({ id: "cut " + st, x: 0, y: H * 0.5, w: 64, h: 64, cls: st }); }
    const r = S3.renderer(W, H);
    r.toneMapping = sc.pbr ? T.ACESFilmicToneMapping : T.NoToneMapping; r.toneMappingExposure = sc.pbr ? (sc.d.exposure ?? 1.05) : 1;
    r.render(scene, camera);
    out.drawImage(r.domElement, 0, 0, W, H);
    const o = new T.Vector3(0, 1, 0).project(camera);
    return { boxes, anchor: [(o.x + 1) / 2 * W, (1 - o.y) / 2 * H] };
  };
})();
