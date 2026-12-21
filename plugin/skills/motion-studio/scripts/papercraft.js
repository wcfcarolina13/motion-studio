// motion-studio papercraft scenes: printed paper people and props standing on a paper ground, shot by a macro lens, with
// a camera that moves on the narrator's words. Load after kit.js, figure.js and set3d.js (the cast's looks and the
// palette are set3d's, so a character keeps its colours in both looks).
//
// The paper itself (printed cards, paper lighting, soft shadows, the lens) is the Papercraft library, MIT, vendored
// unedited in papercraft/ with its own three.js r187 (papercraft/SOURCE.md). The people, props, sets, walk and camera
// here are motion-studio's own. Papercraft's springs, clock, sounds and music are not used.
//
// Everything is a pure function of t: PC.build makes a scene once, PC.draw(scene, t) poses it and renders it. The library
// is ES modules, so it loads after the page: window.STUDIO.ready waits for PC.ready(), and a frame drawn before that is
// left empty and redrawn once the library is in.
//
// Script units are metres, like set3d (floor at y = 0, camera looking down -z). Inside, 1 m is U paper units, because the
// library's defaults (card thickness, fibre, lens) are tuned for a figure about 3.6 units tall.
(function () {
  const K = window.K, F = window.F, PC = window.PC = {};
  const U = 2.1, D = Math.PI / 180, TAU = Math.PI * 2;
  const warn = m => (window.STUDIO.warnings = window.STUDIO.warnings || []).push(m);
  let L3, L2, EX, BG, T;                                 // paperkit-3d, paperkit-2d, the example prints, three

  PC.load = () => PC.loading || (PC.loading = Promise.all([import("./papercraft/lib/paperkit-3d.js"), import("./papercraft/lib/paperkit-2d.js"),
    import("./papercraft/examples/countryside.js"), import("./papercraft/examples/built-ground.js"), import("three")])
    .then(([a, b, c, d, e]) => { L3 = a; L2 = b; EX = c; BG = d; T = e; PC.loaded = true; })
    .catch(e => { PC.failed = `papercraft library did not load (${e && e.message || e}); run longform.py init, and open the film through the preview server`; warn(PC.failed); }));

  // ── grain: "fixed" (one grain for the whole film, the default), "calm" (half strength, a new one 4 times a second),
  // "live" (the library's own: a new one every frame, which costs bitrate) or "off" ──────────────────────────────────
  PC.GRAINS = { fixed: [1, () => 0], calm: [0.5, t => Math.floor(t * 4)], live: [1, t => Math.round(t * 30)], off: [0, () => 0] };
  const GRAIN = 0.012;

  // ── poses: figure.js names work; these ones are redrawn for a jointed paper figure. `hand` picks the near hand ─────
  const HIP = { ls: -34, le: 82 };                       // the far hand rests on the hip
  PC.POSES = {
    stand:   { pose: { ls: 8, le: 16, rs: -5, re: 16, lh: -5, lk: -2, rh: 6, rk: -3, mouth: 0.35 } },
    point:   { pose: { ...HIP, lean: 5, head: -3, rs: 74, re: 20, lh: -11, lk: -3, rh: 12, rk: -8, look: 1, mouth: 0.5, brow: 0.1 }, hand: "point" },
    present: { pose: { ...HIP, lean: -2, head: -4, rs: 44, re: 52, lh: -8, lk: -2, rh: 10, rk: -6, look: 0.5, mouth: 0.9, open: 0.2 }, hand: "open" },
    wave:    { pose: { ls: 8, le: 18, rs: 88, re: 62, lh: -5, lk: -2, rh: 6, rk: -3, head: -5, mouth: 1, open: 0.35 }, hand: "open" },
    shrug:   { pose: { ls: 26, le: 92, rs: 26, re: 92, head: 8, brow: 0.6, mouth: -0.4, look: 0 }, hand: "open" },
  };
  const poseOf = p => typeof p === "string" ? (PC.POSES[p] ? PC.POSES[p].pose : p) : p;
  const handOf = (k) => k.hand || (typeof k.pose === "string" && PC.POSES[k.pose] && PC.POSES[k.pose].hand) || "mitt";
  const HANDS = ["mitt", "point", "open"];

  // ── shared WebGL: one renderer, one sheet of paper and one lens for every papercraft segment in the film ──────────
  let R = null;
  function gl(W, H) {
    if (!R) {
      const r = new T.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true, powerPreference: "high-performance" });
      r.setPixelRatio(1); r.shadowMap.enabled = true; r.shadowMap.type = T.BasicShadowMap;      // the soft-shadow patch reads raw depth
      R = { r, paper: L3.paperTextures(r, { color: "#fbf7ee", seed: 4, unitsPerTile: 5, fibres: 1.5, mottle: 0.08, normalStrength: 3 }), post: null };
    }
    if (R.r.domElement.width !== W || R.r.domElement.height !== H) { R.r.setSize(W, H, false); if (R.post) R.post.setSize(W, H); }
    return R;
  }

  // ── card helpers. ctx: {C: palette, rnd, n(): next seed} ───────────────────────────────────────────────────────────
  const card = (c, [pts, paint], o = {}) => {
    const m = L3.makeCard(pts, { paint, paper: R.paper, thickness: 0.07, edgeWidth: 0.05, pxPerUnit: 72, folds: [], contact: null, back: "mirror", seed: c.n(), ...o });
    if (o.at) m.position.set(...o.at);
    return m;
  };
  const piece = (w, h, name, fn) => L2.drawnPiece(fn, { w, h, name, res: 170, simplify: 0.5, layer: { depth: 0.38 } });      // people: a fine cut, and thin layers so a cuff throws no bruise on a hand
  const flat = (col, felt = 0.5) => P => { P.gradient(L2.shade(col, 0.07), L2.shade(col, -0.08), 0.5); if (felt) P.felt(felt); P.innerShade(L2.shade(col, -0.5), { alpha: 0.22, blurPx: 6 }); };
  const wood = (col, planks, vertical) => EX.paintWood({ wood: col }, { planks, vertical });
  const rect = (w, h) => L2.shape.rect(w, h);
  const rough = (c, w, h, lobes, depth) => L2.roughen(L2.shape.mound(c.rnd, { w, h, lobes, depth }), c.rnd);
  // a folded box: front, two sides and a lid; z is its front face
  function box(c, g, x, y, z, w, h, d, front, side, top) {
    g.add(card(c, [rect(w, h), front], { at: [x, y, z] }));
    for (const s of [-1, 1]) { const m = card(c, [rect(d - 0.1, h), side], { at: [x + s * (w / 2 - 0.05) - s * 0.06, y, z - d / 2] }); m.rotation.y = s * Math.PI / 2; g.add(m); }
    const t = card(c, [rect(w, d), top], { at: [x, y + h, z + 0.08] }); t.rotation.x = -Math.PI / 2; g.add(t);
  }
  const disc = r => L2.fromDrawing(g => L2.draw2.ell(g, 0, r, r, r), { w: r * 2 + 0.1, h: r * 2 + 0.1, name: "disc" });
  const lettering = (P, text, y, size, color, maxWidth) => text && P.text(text, 0, y, { size, color, maxWidth, font: "'Arial Rounded MT Bold', 'Helvetica Neue', Arial, sans-serif", weight: 800 });

  // ── props. Each returns a group in paper units standing on y = 0 and facing +z. `p` is the script's piece ──────────
  const only = (c, pc, o) => { const g = new T.Group(); g.add(card(c, pc, o)); return g; };
  PC.PROPS = {
    tree(c, p) { const h = 3.2 * U, leaf = p.color || (c.rnd() < 0.5 ? c.C.leaf : L2.mix(c.C.leaf, c.C.leafAlt, 0.6));
      return only(c, [L2.roughen(EX.shape.tree(c.rnd, { w: h * 0.82, h, lobes: 8, canopy: 0.76, trunk: 0.26 }), c.rnd),
        EX.paintTree({ leaf, trunk: c.C.woodDark, ink: c.C.ink, accents: [c.C.leafAlt, L2.shade(c.C.leaf, -0.18)] }, { trunkTop: 0.24, berries: 0 })], { pxPerUnit: 44 }); },
    pine(c, p) { const h = 3 * U; return only(c, [EX.shape.pine(c.rnd, { w: h * 0.56, h }), EX.paintPine({ leaf: p.color || L2.shade(c.C.leaf, -0.08), trunk: c.C.woodDark, ink: c.C.ink })], { pxPerUnit: 48 }); },
    bush(c, p) { const w = 1.1 * U, g = new T.Group(), leaf = p.color || c.C.leaf;
      g.add(card(c, [rough(c, w, w * 0.6, 7, 0.16), EX.paintBush({ leaf: L2.shade(leaf, -0.06) }, { bands: 0, motifs: false, grass: false })]),
        card(c, [rough(c, w * 0.76, w * 0.4, 6, 0.14), EX.paintBush({ leaf: L2.mix(leaf, c.C.leafAlt, 0.7) }, { bands: 0, motifs: p.flowers !== false })], { at: [0, 0, 0.35] })); return g; },
    hill(c, p) { const w = 9 * U; return only(c, [rough(c, w, w * 0.22, 5, 0.06), flat(p.color || L2.mix(c.C.leaf, c.C.sky, 0.35), 0.6)], { pxPerUnit: 24 }); },
    cloud(c) { const w = 2 * U; return only(c, [rough(c, w, w * 0.42, 5, 0.2), P => { P.gradient("#ffffff", "#f1f1ec", 0.5); P.felt(0.3); }], { pxPerUnit: 40 }); },
    house(c, p) { return BG.boxHouse({ w: 3.5 * U, d: 2.2 * U, wallH: 2.5 * U, roofH: 1.3 * U, colors: { wall: p.color || c.C.wallAlt, roof: c.C.roof, window: c.C.lamp, door: c.C.book2, ink: c.C.ink }, paper: R.paper, seed: c.n(), chimney: p.chimney === true, print: { pxPerUnit: 44 } }); },
    // a shop front: awning, window, door and a sign that carries `text`
    shop(c, p) { const g = new T.Group(), w = 3 * U, h = 3 * U, col = p.color || c.C.wall, aw = p.accent || c.C.book1, d = 1.4 * U;
      const face = P => { flat(col, 0.7)(P); P.marks("brick", { color: L2.shade(col, -0.35), alpha: 0.18, size: 0.06 });
        P.layer(x => { x.fillStyle = c.C.trim; x.fillRect(-w * 0.45, 0.16 * h, w * 0.56, 0.42 * h); x.fillRect(w * 0.18, 0, w * 0.26, 0.6 * h); }, c.C.trim, { rim: 0.4 });
        P.layer(x => { x.fillRect(-w * 0.42, 0.19 * h, w * 0.5, 0.36 * h); }, c.C.glass, { shadow: 0, lip: 0 });
        P.layer(x => { x.fillRect(w * 0.205, 0, w * 0.21, 0.57 * h); }, c.C.book2); P.layer(x => { x.fillRect(w * 0.24, 0.24 * h, w * 0.14, 0.28 * h); }, c.C.glass, { shadow: 0.5 });
        P.draw(x => { x.fillStyle = c.C.trim; x.fillRect(-w * 0.18, 0.19 * h, 0.06, 0.36 * h); x.beginPath(); x.arc(w * 0.23, 0.2 * h, 0.05, 0, TAU); x.fill(); }); };
      box(c, g, 0, 0, d / 2, w, h, d, face, flat(L2.shade(col, -0.12)), flat(L2.shade(col, -0.2)));
      g.add(awning(c, w * 0.98, 0.5 * U, 0.4 * U, aw, [0, 0.62 * h, d / 2 + 0.06]));
      g.add(card(c, [rect(w * 0.8, 0.15 * h), P => { flat(c.C.paper, 0)(P); lettering(P, p.text, 0.075 * h, 0.1 * h, c.C.ink, w * 0.74); }], { at: [0, 0.81 * h, d / 2 + 0.09], pxPerUnit: 110 })); return g; },
    building(c, p) { const g = new T.Group(), w = 2.4 * U, h = (p.floors || 4) * 1.25 * U, col = p.color || c.C.brick, d = 1.4 * U, lit = c.C.lamp;
      box(c, g, 0, 0, d / 2, w, h, d, P => { flat(col, 0.7)(P); P.marks("brick", { color: L2.shade(col, -0.4), alpha: 0.2, size: 0.05 });
        const n = p.floors || 4, panes = fn => { for (let f = 0; f < n; f++) for (let i = -1; i <= 1; i++) fn(i * w * 0.29, (f + 0.3) * h / n, w * 0.17, h / n * 0.5); };
        P.layer(x => panes((a, b, ww, hh) => x.fillRect(a - ww / 2 - 0.06, b - 0.06, ww + 0.12, hh + 0.12)), c.C.trim); P.layer(x => panes((a, b, ww, hh) => { x.fillStyle = (Math.round(a * 7 + b * 3) & 1) ? lit : c.C.glass; x.fillRect(a - ww / 2, b, ww, hh); }), lit, { shadow: 0.4, lip: 0 }); },
        flat(L2.shade(col, -0.15)), flat(L2.shade(col, -0.25))); return g; },
    lamp(c) { return only(c, [L2.fromDrawing(g => { L2.draw2.rect(g, -0.1, 0, 0.2, 5.2); L2.draw2.ell(g, 0, 5.5, 0.44, 0.44); L2.draw2.rect(g, -0.32, 0, 0.64, 0.2); }, { w: 1.1, h: 6.1, name: "lamp" }),
      P => { P.fill(c.C.ink); P.draw(g => { g.fillStyle = c.C.lamp; g.beginPath(); g.arc(0, 5.5, 0.34, 0, TAU); g.fill(); }); }]); },
    bench(c, p) { const g = new T.Group(), w = 1.5 * U, col = p.color || c.C.wood;
      g.add(card(c, [rect(w, 0.42 * U), wood(col, 3)], { at: [0, 0.5 * U, -0.25 * U] })); const s = card(c, [rect(w, 0.45 * U), wood(col, 3)], { at: [0, 0.45 * U, 0.22 * U] }); s.rotation.x = -Math.PI / 2; g.add(s);
      for (const x of [-0.6, 0.6]) g.add(card(c, [rect(0.16, 0.44 * U), flat(c.C.ink, 0)], { at: [x * U, 0, 0.14 * U] }), card(c, [rect(0.16, 0.9 * U), flat(c.C.ink, 0)], { at: [x * U, 0, -0.31 * U] })); return g; },
    // a sign on a post, lettered with `text` (one or two lines, split on "|")
    sign(c, p) { const g = new T.Group(), w = (p.width || 1.1) * U, h = 0.62 * U, lines = String(p.text || "").split("|");
      g.add(card(c, [rect(0.2, 1.5 * U), wood(c.C.woodDark, 1, true)], { at: [0, 0, 0] }));
      g.add(card(c, [rect(w, h), P => { flat(p.color || c.C.paper, 0)(P); lines.forEach((s, i) => lettering(P, s, h / 2 + ((lines.length - 1) / 2 - i) * h * 0.4, h * (lines.length > 1 ? 0.34 : 0.46), c.C.ink, w * 0.88)); }],
        { at: [0, 1.0 * U, 0.1], pxPerUnit: 130 })); return g; },
    crates(c, p) { const g = new T.Group(), a = p.color || c.C.wood; box(c, g, 0, 0, 0.5, 1.15, 0.92, 1, wood(a, 3), wood(L2.shade(a, -0.15), 3), wood(a, 3)); box(c, g, -0.05, 1.01, 0.42, 0.88, 0.66, 0.8, wood(c.C.book1, 3), wood(L2.shade(c.C.book1, -0.2), 3), wood(c.C.book1, 3)); return g; },
    desk(c, p) { const g = new T.Group(), w = 1.5 * U, a = p.color || c.C.wood; box(c, g, 0, 0.66 * U, 0.35 * U, w, 0.08 * U, 0.7 * U, flat(a), flat(L2.shade(a, -0.15)), wood(a, 3));
      for (const x of [-0.6, 0.6]) box(c, g, x * U, 0, 0.3 * U, 0.2 * U, 0.65 * U, 0.6 * U, wood(L2.shade(a, -0.1), 1, true), wood(L2.shade(a, -0.2), 2), flat(a));
      g.add(card(c, [rect(0.5 * U, 0.34 * U), P => { flat(c.C.metal, 0)(P); P.draw(x => { x.fillStyle = c.C.screen; x.fillRect(-0.22 * U, 0.035 * U, 0.44 * U, 0.27 * U); }); }], { at: [0, 0.75 * U, 0] })); return g; },
    // the coffee cart from the owner's test shot: counter, wheels, striped awning, machine, cups and a jar
    cart(c, p) { const g = new T.Group(), a = p.color || c.C.wood, dk = c.C.woodDark, trim = c.C.trim, aw = p.accent || c.C.book1;
      box(c, g, 0, 0.72, 0.85, 3.7, 1.55, 1.7, wood(a, 1), wood(dk, 3), wood(dk, 2));
      for (let k = 0; k < 4; k++) g.add(card(c, [rect(0.68, 1.12), k % 2 ? wood(dk, 1, true) : flat(c.C.wall)], { at: [-1.32 + k * 0.88, 0.93, 0.96], thickness: 0.05 }));
      box(c, g, 0, 2.27, 1.1, 4.2, 0.2, 2.2, flat(trim), flat(trim), flat(trim));
      for (const x of [-1.2, 1.2]) g.add(card(c, [disc(0.66), flat(c.C.ink, 0)], { at: [x, 0.02, 1.06] }), card(c, [disc(0.3), flat(c.C.wallAlt, 0)], { at: [x, 0.38, 1.2] }));
      for (const x of [-1.82, 1.82]) for (const z of [0.85, -0.75]) g.add(card(c, [rect(0.17, 2.2), wood(dk, 1, true)], { at: [x, 2.5, z] }));
      g.add(awning(c, 4.7, 2.55, 0.72, aw, [0, 4.0, 1.42], 4.68, -1.22));
      box(c, g, -0.75, 2.48, 0.45, 1.15, 1.05, 0.8, P => { flat("#5a5f66")(P); P.draw(x => { x.fillStyle = c.C.ink; x.fillRect(-0.36, 0.14, 0.72, 0.4); x.fillStyle = c.C.book1; x.beginPath(); x.arc(0.36, 0.8, 0.07, 0, TAU); x.fill(); x.fillStyle = c.C.paper; x.fillRect(-0.4, 0.74, 0.5, 0.08); }); }, flat("#51565c"), flat("#666b72"));
      for (let k = 0; k < 3; k++) g.add(card(c, [[[-0.11, 0], [0.11, 0], [0.16, 0.42], [-0.16, 0.42]], P => { flat("#fffaf0", 0)(P); P.draw(x => { x.fillStyle = aw; x.fillRect(-0.2, 0.15, 0.4, 0.1); }); }], { at: [0.35 + k * 0.42, 2.49, 0.72], thickness: 0.04 }));
      g.add(card(c, [L2.fromDrawing(x => { L2.draw2.rect(x, -0.26, 0, 0.52, 0.66, 0.08); L2.draw2.rect(x, -0.2, 0.62, 0.4, 0.14, 0.04); }, { w: 0.7, h: 0.85, name: "jar" }), flat(c.C.wallAlt)], { at: [1.15, 2.49, 0.1] }));
      return g; },
  };
  // a striped awning: a scalloped valance at `at`, and a canopy leaning back from its top edge
  function awning(c, W, slope, drop, col, at, canopyY = at[1] + drop - 0.04, tilt = -1.0) {
    const g = new T.Group(), N = 7, sw = W / N, strip = (h, scallop) => L2.drawnPiece((x, ink) => { for (let k = 0; k < N; k++) { x.fillStyle = ink(k % 2 ? c.C.paper : col); const a = -W / 2 + k * sw;
      if (scallop) { x.beginPath(); x.moveTo(a, h); x.lineTo(a + sw, h); x.lineTo(a + sw, 0.24); x.ellipse(a + sw / 2, 0.24, sw / 2, 0.22, 0, 0, Math.PI, true); x.closePath(); x.fill(); } else L2.draw2.rect(x, a, 0, sw, h); } }, { w: W + 0.1, h: h + 0.1, name: "awning" });
    g.add(card(c, strip(drop, true), { at, folds: ["top"] })); const m = card(c, strip(slope, false), { at: [at[0], canopyY, at[2] + 0.04], folds: ["bottom"] }); m.rotation.x = tilt; g.add(m); return g;
  }

  // ── sets: the ground print, the sky and a starting list of pieces (metres), which the script's `pieces` add to ─────
  PC.SETS = {
    park:   { ground: "leafAlt", path: [-0.5, 1.2], pathColor: "trim", sky: true, pieces: () => [
      { prop: "hill", at: [-4, 0, -12], scale: 1.5 }, { prop: "hill", at: [6, 0, -13], scale: 1.3 }, { prop: "cloud", at: [-3.2, 6.3, -11], drift: 0.12 }, { prop: "cloud", at: [3, 7.4, -11.5], scale: 0.8, drift: 0.12 },
      ...[[2.9, -4.4, 1.2], [-5, -3.8, 1.1], [5, -2.9, 0.95], [0.6, -6.4, 1.3], [-2.4, -7.4, 1.35], [-7.4, -6, 1.3], [7.6, -6, 1.3]].map(([x, z, s]) => ({ prop: "tree", at: [x, 0, z], scale: s, sway: 0.5 })),
      ...[[-1.5, -1.7, 0.75], [3.3, -1.3, 0.8], [-3.6, -1.5, 0.85], [-1.7, 2.5, 0.5], [2.3, 2.3, 0.6]].map(([x, z, s]) => ({ prop: "bush", at: [x, 0, z], scale: s, sway: 0.4 }))] },
    street: { ground: "road", path: [-2.4, 1.3], pathColor: "floor", sky: true, pieces: () => [
      { prop: "building", at: [-5.4, 0, -4.6], floors: 4, color: "brick" }, { prop: "shop", at: [-2.5, 0, -4], color: "wall" }, { prop: "building", at: [0.4, 0, -4.8], floors: 5, color: "wallAlt" },
      { prop: "shop", at: [3.3, 0, -4], color: "rug", accent: "book2" }, { prop: "building", at: [6.2, 0, -4.6], floors: 4, color: "roof" }, { prop: "cloud", at: [-3, 7.6, -9], drift: 0.12 }, { prop: "cloud", at: [3.4, 8.4, -9.5], scale: 0.8, drift: 0.12 },
      { prop: "lamp", at: [-1.2, 0, -1.9], scale: 1.05 }, { prop: "tree", at: [5, 0, -2], scale: 0.85, sway: 0.5 }] },
    plain:  { ground: "floor", sky: false, pieces: () => [] },
  };

  // the ground: one printed sheet (soft washes, short fibres) and, on sets that have one, a torn-paper path across it
  function ground(c, def) {
    const W = 2048, H = 1366, gw = 84, gd = 56, z0 = -32, cv = document.createElement("canvas"); cv.width = W; cv.height = H;
    const g = cv.getContext("2d"), r = L2.rng(20), X = x => (x + gw / 2) / gw * W, Z = z => (z - z0) / gd * H, col = c.C[def.ground] || def.ground;
    g.fillStyle = col; g.fillRect(0, 0, W, H);
    for (let i = 0; i < 160; i++) { const x = r() * W, y = r() * H, q = 40 + r() * 190, a = L2.shade(col, (r() - 0.5) * 0.2), gr = g.createRadialGradient(x, y, 0, x, y, q);
      gr.addColorStop(0, L2.rgba(a, 0.28)); gr.addColorStop(0.8, L2.rgba(a, 0.2)); gr.addColorStop(1, L2.rgba(a, 0)); g.fillStyle = gr; g.fillRect(x - q, y - q, 2 * q, 2 * q); }
    if (def.path) { const pc = c.C[def.pathColor] || def.pathColor, edge = (z, s) => Array.from({ length: 421 }, (_, i) => { const x = -42 + i * 0.2; return [X(x), Z(z * U + s * (0.1 * Math.sin(x * 0.9) + 0.07 * Math.sin(x * 2.3) + (r() - 0.5) * 0.1))]; });
      g.beginPath(); [...edge(def.path[0], 1), ...edge(def.path[1], -1).reverse()].forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p)); g.closePath(); g.fillStyle = pc; g.fill(); g.strokeStyle = "rgba(255,250,236,0.8)"; g.lineWidth = 3; g.stroke(); }
    g.globalCompositeOperation = "multiply"; g.globalAlpha = 0.6; g.fillStyle = g.createPattern(R.paper.sheet, "repeat"); g.fillRect(0, 0, W, H);
    const tex = new T.CanvasTexture(cv); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 8;
    const nm = R.paper.normalMap.clone(); nm.repeat.set(gw / 5, gd / 5); nm.needsUpdate = true;
    const m = new T.Mesh(new T.PlaneGeometry(gw, gd), L3.paperMaterial({ map: tex, normalMap: nm, normalScale: 0.6 })); m.rotation.x = -Math.PI / 2; m.position.set(0, 0, z0 + gd / 2); m.receiveShadow = true;
    const far = new T.Mesh(new T.PlaneGeometry(600, 600), L3.paperMaterial({ color: col })); far.rotation.x = -Math.PI / 2; far.position.y = -0.03; far.receiveShadow = true;
    const out = new T.Group(); out.add(m, far); return out;
  }
  // the backdrop has no fibre and takes no light (lit, the sky went grey on one side) on purpose: the sky (or the wall) is the quiet area that on-screen text sits over
  function backdrop(c, def, sky) {
    const cv = document.createElement("canvas"); cv.width = 4; cv.height = 256; const g = cv.getContext("2d"), gr = g.createLinearGradient(0, 0, 0, 256);
    const a = def.sky ? L2.shade(sky, -0.1) : L2.shade(sky, 0.02), b = L2.mix(sky, "#fdf8ec", def.sky ? 0.35 : 0.15); gr.addColorStop(0, a); gr.addColorStop(1, b); g.fillStyle = gr; g.fillRect(0, 0, 4, 256);
    const tx = new T.CanvasTexture(cv); tx.colorSpace = T.SRGBColorSpace;
    const m = new T.Mesh(new T.PlaneGeometry(190, 80), new T.MeshBasicMaterial({ map: tx })); m.position.set(0, 38, -33); return m;
  }

  // ── people: a side-on paper doll with joints at the shoulders, elbows, hips, knees and ankles, every part its own
  // card, stacked toward the camera in the order a real one would be pinned. Sizes are paper units ───────────────────
  const B = { thigh: 0.64, shin: 0.6, ankle: 0.17, torso: 1.16, head: 0.5, uarm: 0.58, farm: 0.56, step: 0.92 };
  const LEG = B.thigh + B.shin, TH = 0.045, LZ = 0.062;             // card thickness and the spacing between cards
  PC.BODY = B;
  function hairPath(g, st, back) {                                   // on a head of radius 1 at (0, 0), y up, facing +x
    const m = (x, y) => g.moveTo(x, -y), b = (a, c, d, e, f, h) => g.bezierCurveTo(a, -c, d, -e, f, -h), cir = (x, y, r) => { g.beginPath(); g.arc(x, -y, r, 0, TAU); g.fill(); g.beginPath(); };
    g.beginPath();
    if (back) cir(0, 0, 1.03);
    else if (st === "bun") { cir(-0.55, -1.1, 0.42); m(-1.02, 0.2); b(-1.15, -0.9, -0.2, -1.3, 0.45, -1.08); b(0.95, -0.85, 1.05, -0.45, 1, -0.3); b(0.5, -0.62, -0.1, -0.55, -0.45, -0.2); b(-0.62, 0.05, -0.78, 0.25, -1.02, 0.2); }
    else if (st === "cap") { m(-1.04, -0.15); b(-1.05, -1.2, 0.9, -1.25, 1, -0.32); g.lineTo(1.55, 0.24); b(1.5, -0.08, 0.7, -0.08, -1.04, -0.15); }
    else if (st === "curls") { for (let i = 0; i < 9; i++) { const a = Math.PI * (1 + i / 8 * 0.95); cir(Math.cos(a) * 0.92, Math.sin(a) * 0.92, 0.36); } cir(-0.95, 0.25, 0.33); }
    else if (st === "bob") { m(-1.1, 0.75); b(-1.35, -0.6, -0.6, -1.3, 0.25, -1.18); b(1, -1.05, 1.18, -0.45, 1.06, -0.05); b(0.55, -0.6, 0, -0.55, -0.38, -0.38); b(-0.5, 0.15, -0.42, 0.55, -0.3, 0.82); b(-0.6, 0.92, -0.95, 0.9, -1.1, 0.75); }
    else { m(-1.03, 0); b(-1.1, -1, 0.1, -1.32, 0.75, -0.95); b(1.02, -0.75, 1.05, -0.5, 0.98, -0.42); b(0.4, -0.72, -0.2, -0.6, -0.5, -0.3); b(-0.7, -0.1, -0.85, 0.05, -1.03, 0); }
    g.fill();
  }
  function person(c, look, back) {
    const g = new T.Group(), body = new T.Group(), k = 190, D2 = L2.draw2, far = h => L2.shade(h, -0.16); g.add(body);
    // a part drawn with its joint at (0, h) and placed so the joint is the group's origin
    const soft = m => { m.material.forEach(x => x.normalScale && x.normalScale.multiplyScalar(0.55)); return m; };           // a face is small: full fibre reads as dirt
    const part = (parent, z, w, h, name, fn) => { const m = soft(card(c, piece(w, h + 0.2, name, fn), { pxPerUnit: k, thickness: TH, edgeWidth: 0.035, at: [0, -h, z] })); parent.add(m); return m; };
    const joint = (parent, x, y) => { const j = new T.Group(); j.position.set(x, y, 0); parent.add(j); return j; };
    const leg = (z, dark) => { const P = dark ? far(look.pants) : look.pants, S = dark ? far(look.shoes) : look.shoes, hip = joint(body, 0, 0), knee = joint(hip, 0, -B.thigh), foot = joint(knee, 0, -B.shin);
      part(hip, z, 0.5, B.thigh + 0.13, "thigh", (x, ink) => { x.fillStyle = ink(P); D2.rect(x, -0.165, 0, 0.33, B.thigh + 0.27, 0.16); }).position.y = -B.thigh - 0.13;
      part(knee, z + LZ * 0.75, 0.5, B.shin, "shin", (x, ink) => { x.fillStyle = ink(P); D2.rect(x, -0.145, 0, 0.29, B.shin + 0.14, 0.13); });
      part(foot, z + LZ * 1.5, 0.8, B.ankle, "shoe", (x, ink) => { x.fillStyle = ink(S); x.beginPath(); x.moveTo(-0.17, 0); x.lineTo(0.3, 0); x.quadraticCurveTo(0.38, 0.17, 0.16, 0.2); x.lineTo(0.12, 0.3); x.lineTo(-0.17, 0.3); x.closePath(); x.fill(); x.fillStyle = ink("#f3ead6", "print"); D2.rect(x, -0.17, 0, 0.5, 0.045); });
      return { hip, knee, foot }; };
    const arm = (z, dark) => { const S = dark ? far(look.shirt) : look.shirt, N = dark ? far(look.skin) : look.skin, sh = joint(body, 0, 0), el = joint(sh, 0, -B.uarm), hands = {};
      part(sh, z, 0.42, B.uarm + 0.1, "sleeve", (x, ink) => { x.fillStyle = ink(S); D2.rect(x, -0.135, 0, 0.27, B.uarm + 0.23, 0.13); }).position.y = -B.uarm - 0.1;
      for (const h of dark ? ["mitt"] : HANDS) hands[h] = part(el, z + LZ * 0.75, 0.6, B.farm + 0.3, "forearm", (x, ink) => { const y = 0.3;          // the wrist; the hand hangs below it
        x.fillStyle = ink(N); D2.rect(x, -0.085, y - 0.06, 0.17, B.farm + 0.1, 0.08);
        if (h === "point") { D2.ell(x, 0, y - 0.07, 0.12, 0.13); D2.rect(x, -0.02, 0.0, 0.085, 0.24, 0.04); D2.rect(x, -0.16, y - 0.14, 0.12, 0.075, 0.035); }
        else if (h === "open") { D2.ell(x, 0, y - 0.1, 0.11, 0.15); for (const [a, s] of [[-0.065, 0.02], [0, 0], [0.065, 0.02]]) D2.rect(x, a - 0.033, s + 0.01, 0.066, 0.2, 0.033); D2.rect(x, 0.05, y - 0.13, 0.16, 0.07, 0.035); }
        else { D2.ell(x, 0, y - 0.08, 0.12, 0.14); D2.rect(x, 0.04, y - 0.14, 0.1, 0.14, 0.045); }
        x.fillStyle = ink(S); D2.rect(x, -0.115, y + 0.16, 0.23, B.farm - 0.06, 0.1); });
      return { sh, el, hands }; };
    const aF = arm(-LZ * 3.2, true), lF = leg(-LZ * 1.6, true), lN = leg(0, false);
    const tor = joint(body, 0, 0), ty = card(c, piece(1.1, B.torso + 0.3, "torso", (x, ink) => { x.fillStyle = ink(look.shirt); x.beginPath(); x.moveTo(-0.27, 0); x.quadraticCurveTo(0, -0.02, 0.29, 0); x.lineTo(0.35, B.torso - 0.18); x.quadraticCurveTo(0.33, B.torso + 0.05, 0.1, B.torso + 0.08); x.lineTo(-0.12, B.torso + 0.08); x.quadraticCurveTo(-0.36, B.torso + 0.04, -0.36, B.torso - 0.18); x.closePath(); x.fill();
      x.fillStyle = ink(L2.shade(look.shirt, -0.22), "print"); D2.rect(x, -0.28, 0.03, 0.57, 0.05);
      if (look.tie && !back) { x.fillStyle = ink(look.tie); D2.poly(x, [[0.12, B.torso], [0.22, B.torso], [0.26, 0.45], [0.18, 0.34], [0.1, 0.45]]); }
      else if (!back) { x.fillStyle = ink(look.apron || L2.shade(look.shirt, -0.22), "print"); D2.poly(x, [[0.0, B.torso + 0.08], [0.24, B.torso + 0.03], [0.14, B.torso - 0.14]]); } }), { pxPerUnit: k, thickness: TH, edgeWidth: 0.035, at: [0, -0.12, LZ * 1.7] }); tor.add(soft(ty));
    const neck = joint(tor, 0, B.torso - 0.02), hd = joint(neck, 0.03, B.head + 0.06), r = B.head;
    const hc = card(c, piece(1.9, 2, "head", (x, ink) => { x.save(); x.translate(0, 1);
      x.fillStyle = ink(look.skin); D2.rect(x, -0.12, -r - 0.16, 0.24, 0.3, 0.06); x.fillStyle = ink(look.skin); D2.ell(x, 0, 0, r * 0.97, r);
      if (!back) { x.fillStyle = ink(L2.shade(look.skin, -0.1)); D2.ell(x, -0.26, -0.05, 0.085, 0.1); }
      if (look.hairStyle === "cap" && !back) { x.fillStyle = ink(look.hair); D2.ell(x, -0.4, -0.06, 0.11, 0.2); }
      x.fillStyle = ink(look.hairStyle === "cap" ? look.cap : look.hair); x.save(); x.scale(r, r); hairPath(x, look.hairStyle, back); x.restore();
      if (back && look.hairStyle === "bun") D2.ell(x, 0, r * 0.95, r * 0.42, r * 0.4);
      if (!back) { x.fillStyle = ink(L2.mix(look.skin, "#d8573f", 0.35), "print"); D2.ell(x, 0.36, -0.16, 0.085, 0.05); }
      x.restore(); }), { pxPerUnit: k, thickness: TH, edgeWidth: 0.04, at: [0, -1, LZ * 2.6] }); hd.add(soft(hc));
    // the face is printed ink a hair in front of the head card, so it can blink, look and talk without a new print
    const fz = LZ * 2.6 + TH / 2 + 0.006, ink = L3.paperMaterial({ color: "#2a2422" }), face = new T.Group(); face.position.z = fz; if (!back) hd.add(face);
    const ell = (rx, ry) => new T.Mesh(new T.ShapeGeometry(new T.Shape().absellipse(0, 0, rx, ry, 0, TAU), 20), ink);
    const eyes = [ell(0.04, 0.072), ell(0.044, 0.078)], brows = [0, 1].map(() => new T.Mesh(new T.PlaneGeometry(0.15, 0.028), L3.paperMaterial({ color: L2.shade(look.hair, -0.1) }))), mouth = new T.Mesh(new T.BufferGeometry(), ink);
    face.add(...eyes, ...brows, mouth);
    const aN = arm(LZ * 3.8, false);
    return { g, body, tor, neck, hd, lF, lN, aF, aN, eyes, brows, mouth, mouths: {}, look, back };
  }
  // the mouth: a strip between a lower and an upper curve, rebuilt only for a shape not seen before
  function mouthShape(P, m, op) {
    const key = [Math.round(m * 6), Math.round(op * 8)].join();
    if (!P.mouths[key]) { const [a, b] = key.split(",").map(Number), c = a / 6 * 0.055, o = b / 8 * 0.11, w = 0.105, s = new T.Shape(), n = 14, at = (i, d) => { const u = i / n * 2 - 1; return [u * w, c * (u * u - 0.5) * 1.5 + d * (1 - u * u)]; };
      for (let i = 0; i <= n; i++) s[i ? "lineTo" : "moveTo"](...at(i, 0.014 + o * 0.35)); for (let i = n; i >= 0; i--) s.lineTo(...at(i, -0.014 - o)); s.closePath(); P.mouths[key] = new T.ShapeGeometry(s); }
    P.mouth.geometry = P.mouths[key];
  }

  // ── the walk. Feet are planted: each foot stays where it landed while the body passes over it, then swings two steps
  // ahead. A walk is cut into a whole number of steps, so it starts and ends with the feet together. Pure in d, the
  // distance covered. Returns each foot's offset from the hips along the path, its lift and its pitch ────────────────
  PC.gait = (d, total, step = B.step) => {
    const N = Math.max(1, Math.round(total / step)), S = total / N, x = Math.max(0, Math.min(total, d));
    const foot = side => {                                         // side 1 takes steps 1, 3, 5...; side 0 takes 2, 4, 6...
      let at = 0, o = { x: 0, lift: 0, pitch: 0 };
      for (let i = side ? 1 : 2; i <= N + 1; i += 2) {
        const to = Math.min(i, N) * S, a = Math.max(0, (i - 1.5) * S), b = Math.min(total, (i - 0.5) * S);
        if (x <= a) break;
        if (x >= b) { at = to; continue; }
        const u = (x - a) / (b - a), e = u * u * (3 - 2 * u), h = Math.sin(Math.PI * Math.pow(u, 0.8));
        o = { x: 0, lift: 0.17 * h, pitch: h * (-34 * (1 - u) + 16 * u) }; at += (to - at) * e; break;
      }
      return { ...o, x: at - x };
    };
    return { near: foot(1), far: foot(0), phase: x / S, step: S, steps: N };
  };
  // distance along a walk of length D lasting T seconds: an even pace, with a short start and stop
  PC.travel = (t, dur, dist) => { const r = Math.min(0.35, dur / 3), v = dist / (dur - r), u = Math.max(0, Math.min(dur, t));
    return u < r ? v * u * u / (2 * r) : u > dur - r ? dist - v * (dur - u) * (dur - u) / (2 * r) : v * (u - r / 2); };
  // two-bone reach from the hips to an ankle: [thigh angle, knee angle], 0 hangs straight down, the knee bends forward
  PC.reach = (dx, dy, a = B.thigh, b = B.shin) => { const L = Math.min(a + b - 1e-3, Math.max(Math.abs(a - b) + 1e-3, Math.hypot(dx, dy))), base = Math.atan2(dx, -dy);
    const hip = Math.acos(Math.max(-1, Math.min(1, (a * a + L * L - b * b) / (2 * a * L)))), knee = Math.PI - Math.acos(Math.max(-1, Math.min(1, (a * a + b * b - L * L) / (2 * a * b))));
    return [base + hip, -knee]; };
  const ankleOf = (h, k) => [Math.sin(h * D) * B.thigh + Math.sin((h + k) * D) * B.shin, -Math.cos(h * D) * B.thigh - Math.cos((h + k) * D) * B.shin];

  // pose one person at t. p: a figure.js pose object; walk: PC.gait's result or null; w: how much of the walk shows (0-1)
  function posePerson(P, p, walk, w, talk, hand, aim) {
    const s = Math.sin(walk ? walk.phase * Math.PI : 0) * w, rest = { n: ankleOf(p.rh, p.rk), f: ankleOf(p.lh, p.lk) };
    // the hips: the longer leg of the pose stands on the ground; a walk dips a little between steps
    const stand = Math.max(-rest.n[1], -rest.f[1]), dip = walk ? (LEG - Math.sqrt(LEG * LEG - walk.step * walk.step / 4)) * (1 - Math.cos(TAU * walk.phase)) / 2 + 0.02 * w : 0;
    const hy = B.ankle + stand - dip; P.body.position.y = hy + (p.breath || 0) * 0.006;
    const put = (L, r, f) => { const x = r[0] + (f ? f.x : 0), y = (f ? f.lift : 0) + B.ankle - hy + (f ? 0 : stand + r[1]), [h, k] = PC.reach(x, y), pitch = f ? f.pitch * D : 0;
      L.hip.rotation.z = h; L.knee.rotation.z = k; L.foot.rotation.z = pitch - h - k; };
    put(P.lN, rest.n, walk && walk.near); put(P.lF, rest.f, walk && walk.far);
    const lean = (p.lean + 4 * w) * D; P.tor.rotation.z = -lean;
    const sy = B.torso - 0.17, sx = Math.sin(lean) * sy, shY = Math.cos(lean) * sy;
    const limb = (A, sh, el, off) => { A.sh.position.set(sx + off, shY, 0); A.sh.rotation.z = sh * D; A.el.rotation.z = el * D; };
    let rs = K.lerp(p.rs, 0, w * 0.8) - 27 * s, re = K.lerp(p.re, 26, w * 0.8) + 12 * Math.max(0, -s);
    if (aim) { const a = Math.atan2(aim[0] - sx, -(aim[1] - hy - shY)) / D; rs = K.lerp(rs, a - 9, aim[2]); re = K.lerp(re, 12, aim[2]); }      // the arm points at something in the set
    limb(P.aN, rs, re, 0.02); limb(P.aF, K.lerp(p.ls, 0, w * 0.8) + 27 * s, K.lerp(p.le, 26, w * 0.8) + 12 * Math.max(0, s), -0.04);
    for (const h of HANDS) P.aN.hands[h].visible = h === hand;
    P.neck.rotation.z = lean * 0.75; P.hd.rotation.z = -p.head * D * 0.9;
    if (P.back) return;
    const lx = p.look * 0.07, ly = -p.lookY * 0.05, bl = Math.max(0.1, 1 - p.blink);
    P.eyes.forEach((e, i) => { e.position.set((i ? 0.27 : 0.04) + lx, -0.0 + ly, 0); e.scale.y = bl; });
    P.brows.forEach((e, i) => { e.position.set((i ? 0.28 : 0.03) + lx, 0.135 + ly + Math.abs(p.brow) * 0.015, 0); e.rotation.z = (i ? -1 : 1) * p.brow * 0.3; });
    mouthShape(P, p.mouth, Math.max(p.open, talk)); P.mouth.position.set(0.17 + lx * 0.8, -0.215 + ly * 0.5, 0);
  }

  // ── camera: set3d's grammar. Keys {t, pos, look, fov?, cut?, move?} or {t, shot, on, side}. `on` takes a cast id, a
  // piece's id, or a list of them ────────────────────────────────────────────────────────────────────────────────────
  // [sideways offset, camera height, distance, look height] in metres
  const SHOTS = { wide: [0, 2.0, 7.4, 1.35], med: [0.4, 1.6, 4.5, 1.15], close: [0.3, 1.5, 2.7, 1.35], low: [0.8, 0.45, 3.4, 1.35], high: [0.3, 4.2, 5.0, 0.7] };
  PC.SHOTS = SHOTS;
  function camKey(k, sc) {
    if (!k.shot) return { pos: k.pos || [0, 2, 7.4], look: k.look || [0, 1.3, 0], fov: k.fov || sc.fov0 };
    const ids = k.on == null ? Object.keys(sc.cast) : [].concat(typeof k.on[0] === "number" ? [k.on] : k.on), at = ids.map(i => Array.isArray(i) ? i : sc.cast[i] ? sc.cast[i].posAt(k.t) : sc.byId[i]).filter(Boolean);
    const m = at.length ? at.reduce((a, b) => [a[0] + b[0] / at.length, a[1] + b[1] / at.length], [0, 0]) : [0, 0], s = SHOTS[k.shot] || SHOTS.med;
    return { pos: [m[0] + s[0] * (k.side || 1), s[1], m[1] + s[2] * (sc.tall && k.shot === "wide" ? 1.15 : 1)], look: [m[0], s[3] - (sc.tall ? s[2] * 0.12 : 0), m[1]], fov: k.fov || sc.fov0 };      // a Short's captions cross at two thirds down: its subject sits above them
  }
  function cameraAt(sc, t) {
    const ks = sc.cams; let i = 0; while (i + 1 < ks.length && t >= ks[i + 1].t) i++;
    const cur = camKey(ks[i], sc), prev = i ? camKey(ks[i - 1], sc) : cur, mv = ks[i].cut || !i ? 0 : ks[i].move ?? 1.1, u = mv ? K.eio(K.prog(t, ks[i].t, ks[i].t + mv)) : 1;
    const mix = (a, b) => a.map((v, j) => K.lerp(v, b[j], u)), pos = mix(prev.pos, cur.pos), look = mix(prev.look, cur.look), v = look.map((x, j) => x - pos[j]), dist = Math.hypot(...v);
    // the hold's slow push, carried through the next move so the camera never jumps when a key lands
    const push = (j, tt) => Math.min(dist * 0.2, sc.drift * Math.max(0, tt - ks[j].t)), q = K.lerp(i && !ks[i].cut ? push(i - 1, ks[i].t) : 0, 0, u) + push(i, t);
    return { pos: pos.map((x, j) => x + v[j] / dist * q), look, fov: K.lerp(prev.fov, cur.fov, u) };
  }

  // ── what a script can get wrong, checked when the page loads (no library needed) ───────────────────────────────────
  PC.lint = (s, film = {}) => {
    const d = s.data || {}, say = m => warn(`${s.id}: papercraft ${m}`), pick = (what, v, set) => { if (v != null && !(v in set)) say(`${what} "${v}" is not one of ${Object.keys(set).join(", ")}`); };
    pick("set", d.set, PC.SETS); pick("grain", d.grain ?? film.grain, PC.GRAINS); (d.pieces || []).forEach(p => pick("prop", p.prop ?? "(none)", PC.PROPS));
    const ids = new Set([...(d.cast || []).map(c => c.id), ...(d.pieces || []).map(p => p.id)].filter(Boolean)), known = { ...F.POSES, ...PC.POSES };
    (d.cast || []).forEach(c => { if (typeof c.look === "string") pick("look", c.look, window.S3.LOOKS); [c, ...(c.keys || [])].forEach(k => { if (typeof k.pose === "string") pick("pose", k.pose, known); if (typeof k.aim === "string" && !ids.has(k.aim)) say(`aim "${k.aim}" is not a cast or piece id`); }); });
    (d.camera || []).forEach(k => { pick("shot", k.shot, SHOTS); (k.on && typeof k.on[0] === "number" ? [] : [].concat(k.on ?? [])).forEach(i => { if (!ids.has(i)) say(`camera "on" names "${i}", which is not a cast or piece id`); }); });
  };

  // ── build one segment's scene ─────────────────────────────────────────────────────────────────────────────────────
  // data: {set: "park"|"street"|"plain", pieces: [{prop, id?, at: [x, y, z], scale?, yaw?, color?, text?, sway?, drift?,
  // rise?: {at}}], bare?: true (leave out the set's own pieces), cast: [{id, look, at: [x, z], face, back, talks, pose,
  // keys: [{at, pose?, to?, walk?, face?, aim?}]}], camera, rise?: true, text: [...], grain?, light?, palette?, drift?}
  const flatten = a => a.length === 2 ? [a[0], 0, a[1]] : a;
  PC.build = (s, o) => {
    gl(o.W, o.H);
    const d = s.data || {}, film = o.film || {}, C = Object.assign({}, window.S3.PALETTE, film.palette || {}, d.palette || {}), def = PC.SETS[d.set || "park"] || PC.SETS.park;
    let seed = 11; const c = { C, rnd: L2.rng(d.seed || 77), n: () => (seed += 1) }, scene = new T.Scene(), col = v => C[v] || v;
    const sky = col(d.sky || (def.sky ? "sky" : "paper")); scene.background = new T.Color(L2.mix(sky, "#fdf8ec", 0.5)); scene.add(ground(c, def), backdrop(c, def, sky));
    const riseAt = r => typeof r === "object" ? r.t ?? s.t0 : typeof r === "number" ? r : s.t0 + 0.15;      // {at: "a phrase"}, film seconds, or true: as the scene opens
    const riseAll = d.rise != null && d.rise !== false ? riseAt(d.rise) : null, byId = {};
    const pieces = [...(d.bare ? [] : def.pieces()), ...(d.pieces || [])].filter(p => PC.PROPS[p.prop]).map((p, i) => {
      const at = flatten(p.at || [0, 0]), q = { ...p }; if (p.color) q.color = col(p.color); if (p.accent) q.accent = col(p.accent);
      const g = PC.PROPS[p.prop](c, q), hinge = new T.Group(), root = new T.Group(); hinge.add(g); root.add(hinge); hinge.scale.setScalar(p.scale || 1);
      root.position.set(at[0] * U, at[1] * U + 0.01 + i * 0.0004, at[2] * U); root.rotation.y = (p.yaw || 0) * D; scene.add(root); if (p.id) byId[p.id] = [at[0], at[2], at[1] + (p.aim_y ?? 1) * (p.scale || 1)];
      // pop-up: nearer pieces rise first, as in a real book; a piece in the air (a cloud) just stays
      const rise = p.rise != null && p.rise !== false ? riseAt(p.rise) : riseAll != null && at[1] < 0.5 ? riseAll + Math.max(0, 1.6 - at[2]) * 0.09 : null;
      return { p, g, hinge, root, at, rise };
    });
    const cast = {};
    (d.cast || []).forEach((m, i) => {
      const look = typeof m.look === "object" ? Object.assign({}, window.S3.LOOKS.ada, m.look) : window.S3.LOOKS[m.look] || Object.values(window.S3.LOOKS)[i % 5], P = person(c, look, m.back); scene.add(P.g);
      const keys = (m.keys || []).map(k => ({ ...k, t: k.t ?? s.t0 })).sort((a, b) => a.t - b.t), legs = []; let here = m.at || [0, 0];
      keys.filter(k => k.to).forEach(k => { const dist = Math.hypot(k.to[0] - here[0], k.to[1] - here[1]); if (dist < 0.02) return; const a = Math.max(k.t, legs.length ? legs[legs.length - 1].b : -1e9); legs.push({ a, b: a + (k.walk || Math.max(0.7, dist / 1.15)), from: here, to: k.to, dist }); here = k.to; });
      const posAt = t => { let p = m.at || [0, 0]; for (const l of legs) { if (t >= l.b) p = l.to; else if (t > l.a) { const u = PC.travel(t - l.a, l.b - l.a, l.dist) / l.dist; p = [K.lerp(l.from[0], l.to[0], u), K.lerp(l.from[1], l.to[1], u)]; } } return p; };
      // which way it faces, as [time, -1 | 1] turns; a turn flips the card through its edge over 0.3 s
      const turns = [[-1e9, m.face === "left" ? -1 : 1], ...legs.filter(l => Math.abs(l.to[0] - l.from[0]) > 0.05).map(l => [l.a, l.to[0] > l.from[0] ? 1 : -1]), ...keys.filter(k => k.face).map(k => [k.t, k.face === "left" ? -1 : 1])].sort((a, b) => a[0] - b[0]);
      const faceAt = t => { let f = turns[0][1]; for (const [a, v] of turns.slice(1)) { if (t < a) break; f = K.lerp(f, v, K.smooth(K.prog(t, a, a + 0.3))); } return f; };
      const poses = [[s.t0 - 1, poseOf(m.pose || "stand")], ...keys.filter(k => k.pose).map(k => [k.t - 0.05, poseOf(k.pose)])];
      cast[m.id || "c" + i] = { m, P, keys, legs, posAt, faceAt, poses, seed: i * 3 + 1, H: 3.7 / U };
    });
    const LT = d.light || {}, az = (LT.az ?? -48) * D, el = (LT.el ?? 42) * D, keyDir = [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
    const lights = L3.paperLights(scene, { key: LT.warm || "#fff0dc", keyIntensity: 3, keyDir, fill: "#f2e6d6", fillIntensity: 0.95, sky: "#fff6ea", ground: "#b9ab92", skyIntensity: 0.5, shadowExtent: 40, distance: 90, mapSize: 4096 });
    L3.enableSoftShadows(lights.key, { softness: 0.26, maxPenumbra: 1.3 });
    const off = [lights.key, lights.fill].map(l => l.position.clone().sub(l.target.position));
    const cams = (d.camera && d.camera.length ? d.camera : [{ shot: "wide" }]).map(k => ({ ...k, t: k.t ?? s.t0 })).sort((a, b) => a.t - b.t);
    return { s, d, scene, cast, pieces, byId, lights, off, cams, camera: new T.PerspectiveCamera(35, o.W / o.H, 0.5, 400), tall: o.H > o.W, fov0: o.H > o.W ? 52 : 34, drift: d.drift ?? 0.06, grain: PC.GRAINS[d.grain ?? film.grain ?? "fixed"] || PC.GRAINS.fixed, lens: { ...(film.lens || {}), ...(d.lens || {}) } };
  };
  PC.dispose = sc => { const seen = new Set(), shared = new Set([R.paper.map, R.paper.normalMap]);
    sc.scene.traverse(m => { if (m.geometry) m.geometry.dispose(); [].concat(m.material || []).forEach(x => { if (seen.has(x)) return; seen.add(x); for (const k of ["map", "emissiveMap", "normalMap"]) if (x[k] && !shared.has(x[k])) x[k].dispose(); x.dispose(); }); });
    Object.values(sc.cast).forEach(c => Object.values(c.P.mouths).forEach(g => g.dispose())); if (sc.lights.key.shadow.map) sc.lights.key.shadow.map.dispose(); };

  // a film can hold many segments and each has its own prints, so only the last few scenes stay in memory
  const live = new Map();
  PC.KEEP = 3;
  PC.scene = (s, o) => { let sc = live.get(s); if (sc) live.delete(s); else sc = PC.build(s, o); live.set(s, sc);
    while (live.size > PC.KEEP) { const [k, v] = live.entries().next().value; live.delete(k); PC.dispose(v); } return sc; };

  // ── pose everything at t, render, and copy the frame into the segment's own canvas. Returns screen boxes for check ──
  PC.draw = (sc, t, out, W, H, words) => {
    const { r, paper } = gl(W, H), { scene, camera } = sc; void paper;
    // the rise is slow on purpose: at 7.5 a front full of windows swept past fast enough to fail check's flash limit
    sc.pieces.forEach(({ p, g, hinge, root, at, rise }) => {
      const up = rise == null ? 1 : K.step(t, rise, 5, 0.72), sway = p.sway ? Math.sin(t * 1.1 + at[0]) * p.sway * D : 0;
      hinge.rotation.x = (Math.min(up, 1.12) - 1) * (Math.PI / 2 - 0.01); hinge.rotation.z = sway; hinge.visible = rise == null || t > rise; hinge.scale.setScalar((p.scale || 1) * (rise == null ? 1 : Math.max(0.001, K.smooth(K.prog(t, rise, rise + 0.3)))));      // it grows as it lifts, or a flat card would blink in
      if (g.userData.follow) g.userData.follow(Math.max(0, Math.min(1, up)));
      if (p.drift) root.position.x = (at[0] + p.drift * (t - sc.s.t0)) * U; });
    const cam = cameraAt(sc, t); camera.position.set(...cam.pos.map(v => v * U)); camera.fov = cam.fov; camera.updateProjectionMatrix(); camera.lookAt(...cam.look.map(v => v * U)); camera.updateMatrixWorld();
    const boxes = [], scr = (x, y, z) => { const v = new T.Vector3(x * U, y * U, z * U).project(camera); return [(v.x + 1) / 2 * W, (1 - v.y) / 2 * H]; };
    let subject = null;
    Object.entries(sc.cast).forEach(([id, m]) => {
      const [x, z] = m.posAt(t), f = m.faceAt(t), sg = f < 0 ? -1 : 1; let p = F.idle(t, m.seed, F.at(t, m.poses, { anticipate: true })), walk = null, w = 0;
      for (const l of m.legs) if (t > l.a && t < l.b) { const T0 = l.b - l.a; walk = PC.gait(PC.travel(t - l.a, T0, l.dist) * U, l.dist * U); w = K.smooth(K.prog(t, l.a, l.a + 0.3)) * (1 - K.smooth(K.prog(t, l.b - 0.3, l.b))); }
      let talk = 0; if (m.m.talks && words) for (const q of words) if (t >= q[1] && t <= q[2]) { talk = 0.2 + 0.45 * Math.abs(Math.sin((t - q[1]) * 17)); break; }
      let key = { pose: m.m.pose || "stand" }, aim = null; for (const k of m.keys) if (k.pose && t >= k.t) key = k;
      if (key.aim) { const a = typeof key.aim === "string" ? (sc.byId[key.aim] || [...m.posAt(t), 1]) : [key.aim[0], key.aim[2], key.aim[1]], n = K.step(t, key.t, 11, 0.7); aim = [(a[0] - x) * U * sg, a[2] * U, n]; }
      if (key.pose === "wave") p = { ...p, re: p.re + 16 * Math.sin((t - (key.t || 0)) * 9) };
      posePerson(m.P, p, walk, w, talk, t >= (key.t ?? -1e9) + 0.08 ? handOf(key) : "mitt", aim);
      // the doll leans its face toward the lens, and shows its edge for a moment as it turns round
      const yaw = Math.max(-24, Math.min(24, Math.atan2(cam.pos[0] - x, cam.pos[2] - z) / D * 0.7)) * D;
      m.P.g.position.set(x * U, 0.012, z * U); m.P.g.scale.x = sg; m.P.g.rotation.y = yaw + sg * (1 - Math.abs(f)) * Math.PI / 2 * 0.98;
      const a = scr(x, m.H, z), b = scr(x, 0, z), h = b[1] - a[1]; boxes.push({ id, x: b[0] - h * 0.3, y: a[1], w: h * 0.6, h, cls: (typeof key.pose === "string" ? key.pose : "pose") + (f < 0 ? " l" : " r") });
      subject = subject || [x, z];
    });
    sc.pieces.forEach(({ p, at, rise }, i) => { if (rise == null && !p.id) return; const s = scr(...at); boxes.push({ id: "piece " + i, x: s[0] - 32, y: s[1] - 64, w: 64, h: 64, cls: rise == null || t >= rise ? "up" : "down" }); });
    // shadows follow the look point in whole shadow texels, so their edges don't crawl while the camera moves
    const tx = 80 / 4096, cx = Math.round(cam.look[0] * U / tx) * tx, cz = Math.round(cam.look[2] * U / tx) * tx;
    [sc.lights.key, sc.lights.fill].forEach((l, i) => { l.target.position.set(cx, 0, cz); l.position.copy(l.target.position).add(sc.off[i]); l.target.updateMatrixWorld(); });
    L3.PAPER_LIGHT.leak.value.set(sc.d.light && sc.d.light.leak || "#4d4a3c");
    if (!R.post) R.post = new L3.PaperPost(r, scene, camera); const post = R.post; if (post.H !== H) post.setSize(W, H);
    post.scene = scene; post.camera = camera; post.bandScale = H > W ? 0.8 : 1;
    Object.assign(post.o, L3.LENS_DEFAULTS, { haze: "#cfe2e4", hazeStart: 34, hazeEnd: 95, hazeAmount: 0.12, focusBand: 0.62, ramp: 0.5, maxBlur: 7, tint: [1.02, 0.99, 0.975], saturation: 1.0, greenDesat: 0.2, exposure: 0.88, contrast: 1.12, vignette: 0.02, falloff: 0.04, falloffTint: 0.02 }, sc.lens, { grain: (sc.lens.grain ?? GRAIN) * sc.grain[0] }); post.apply();
    post.focus.set(cam.look[0] * U, 1.1 * U, (subject ? subject[1] : cam.look[2]) * U);
    post.render((sc.grain[1](t) + 0.5) / 60);
    out.drawImage(r.domElement, 0, 0, W, H);
    return { boxes, anchor: scr(0, 1, 0) };
  };
})();
