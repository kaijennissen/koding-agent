// KAI impossible knot: generator for the logo drawings in this folder.
//
// One closed square beam spells k, a and i: stem, arm, i, the a's base, left leg and right leg,
// then the k's leg back into the stem. It is drawn two ways:
//   A  colour  flat-shaded beams on the isometric lattice (blend, letters or mono), optional grid
//   B  pencil  a hand-drawn construction drawing: outlines, hatching and orientation lines
//
// Runs in the browser (index.html loads it) and in Node, without dependencies:
//   node docs/logo/kai-knot.js        rewrites the SVG exports next to this file and the README header
"use strict";

/* ============================================================ colour (OKLab / OKLCH) */
const lin = c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
const gam = c => c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
function hex2lab(h) {
  const [r, g, b] = [1, 3, 5].map(i => lin(parseInt(h.slice(i, i + 2), 16) / 255));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
          1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
          0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}
function lab2hex(L, a, b) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  const rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s];
  return "#" + rgb.map(c => Math.round(Math.max(0, Math.min(1, gam(Math.max(0, c)))) * 255).toString(16).padStart(2, "0").toUpperCase()).join("");
}
const toLch = h => { const [L, a, b] = hex2lab(h); return [L, Math.hypot(a, b), ((Math.atan2(b, a) * 180 / Math.PI) + 360) % 360]; };
const fromLch = (L, C, H) => lab2hex(L, C * Math.cos(H * Math.PI / 180), C * Math.sin(H * Math.PI / 180));
function lchMix(h1, h2, t) {
  const [L1, C1, H1] = toLch(h1), [L2, C2, H2] = toLch(h2), dH = ((H2 - H1 + 540) % 360) - 180;
  return fromLch(L1 + (L2 - L1) * t, C1 + (C2 - C1) * t, H1 + dH * t);
}
// lighten/darken in OKLCH, nudging the hue up to `deg` towards blue (cool shadows)
function cool(h, dL, dC, deg) {
  const [L, C, H] = toLch(h), d = ((265 - H + 540) % 360) - 180;
  return fromLch(Math.max(0, Math.min(1, L + dL)), C * dC, H + Math.max(-deg, Math.min(deg, d)));
}
const faceCache = new Map();
function faces(h) {   // (top, left = +y face, right = +x face), light from the upper left
  if (!faceCache.has(h)) faceCache.set(h, [cool(h, 0.08, 0.85, 0), h, cool(h, -0.16, 1, 8)]);
  return faceCache.get(h);
}
function ramp(stops, t) {   // cyclic OKLCH gradient through [[t, hex]] stops
  const st = [...stops, [stops[0][0] + 1, stops[0][1]]];
  t = ((t % 1) + 1) % 1; if (t < st[0][0]) t += 1;
  for (let i = 0; i < st.length - 1; i++) {
    const [ta, ca] = st[i], [tb, cb] = st[i + 1];
    if (ta <= t && t <= tb) return lchMix(ca, cb, tb > ta ? (t - ta) / (tb - ta) : 0);
  }
  return st[st.length - 1][1];
}
function rng(seed) {   // mulberry32: the same strokes on every redraw
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/* ============================================================ lattice */
const K3 = Math.sqrt(3) / 2;
const AXIS = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };
const OMIT = { x: "right", y: "left", z: "top" };          // face shared with the previous cube
const FIDX = { top: 0, left: 1, right: 2 };
const proj = ([x, y, z]) => [K3 * (x - y), 0.5 * (x + y) - z];

function walk(start, moves) {
  let p = [...start]; const out = [[p, 0, 0]];
  moves.forEach(([m, n], si) => {
    const sgn = m[0] === "-" ? -1 : 1, d = AXIS[m.at(-1)];
    for (let i = 1; i <= n; i++) { p = p.map((v, j) => v + sgn * d[j]); out.push([p, si, i]); }
  });
  return out;
}
// A closed beam. The depth key falls by one per cube; at a seam it jumps up, and the face towards the
// previous cube is left out, so the jump can't be seen. Isometric projection flattens (1,1,1), so the
// loop closes on screen although it ends K(1,1,1) away from where it started: that is the impossibility.
function loop(start, moves, seams = {}) {
  const all = walk(start, moves), pts = all.slice(0, -1), N = pts.length;
  let key = 0;
  const cubes = pts.map(([pos, si, j], i) => {
    const mv = i === 0 ? moves[0][0] : moves[si][0];
    const omit = new Set();
    if (seams[`${si},${j}`]) { key += seams[`${si},${j}`]; omit.add(OMIT[mv.at(-1)]); }
    if (i === 0) omit.add(OMIT[mv.at(-1)]);
    const c = { pos, key, axis: "xyz".indexOf(mv.at(-1)), sign: mv[0] === "-" ? -1 : 1, omit, seg: si, j, idx: i, n: N };
    key -= 1;
    return c;
  });
  cubes.closure = all.at(-1)[0].map((v, i) => v - start[i]);   // where the loop "should" have closed
  return cubes;
}
// visible faces of a cube, split into k strips along the beam; s = position along the loop in cubes
function* faceStrips(c, k) {
  const [x, y, z] = c.pos, P = v => proj([x + v[0], y + v[1], z + v[2]]);
  for (const [name, nax] of [["top", 2], ["left", 1], ["right", 0]]) {
    if (c.omit.has(name)) continue;
    const others = [0, 1, 2].filter(a => a !== nax);
    const vec = (a, ua, b, ub) => { const v = [0, 0, 0]; v[nax] = 1; v[a] = ua; v[b] = ub; return v; };
    if (others.includes(c.axis) && k > 1) {
      const b = others.find(a => a !== c.axis);
      for (let s = 0; s < k; s++) {
        const u0 = s / k, u1 = (s + 1) / k, um = (u0 + u1) / 2, frac = c.sign > 0 ? um : 1 - um;
        yield [name, [P(vec(c.axis, u0, b, 0)), P(vec(c.axis, u1, b, 0)), P(vec(c.axis, u1, b, 1)), P(vec(c.axis, u0, b, 1))], c.idx + frac - 0.5];
      }
    } else {
      const [a, b] = others;
      yield [name, [P(vec(a, 0, b, 0)), P(vec(a, 1, b, 0)), P(vec(a, 1, b, 1)), P(vec(a, 0, b, 1))], c.idx];
    }
  }
}

/* ============================================================ the knot */
// stem-low, arm, i, a base, a left leg, a right leg, k leg, stem-up
function knot(h = 10, q = 14, gap = 4) {
  const r = q + gap, m = r + gap, n = q + gap, L = h + q + 3 * gap, t = L - gap, hs = Math.floor(h / 2);
  const moves = [["-z", hs], ["-y", L], ["-z", m], ["-x", r], ["-y", q], ["-z", n], ["-x", t], ["-z", h - hs]];
  const st = [0]; moves.forEach(([, n_]) => st.push(st.at(-1) + n_));
  // seam in the a's left leg: the k leg must stay behind the arm, the a's right leg in front of its base
  const lo = st[6] - st[3], hi = st[6] - st[2], J = Math.floor((lo + hi) / 2);
  const cubes = loop([0, 0, hs], moves, { [`4,${Math.floor(q / 2)}`]: J });
  return { cubes, moves, st, N: st.at(-1) };
}
const KNOT = knot();
const SEG_LETTER = ["k", "k", "i", "a", "a", "a", "k", "k"];
const PAL = { dark: { k: "#FF00D4", a: "#006FFF", i: "#A9FF17" }, light: { k: "#F000C8", a: "#006FFF", i: "#86D800" } };
const MONO = { dark: ["#FFFFFF", "#D6D6DE", "#9A9AA8"], light: ["#5E5E6E", "#30303B", "#14141A"] };
// each letter holds its colour; neighbours blend over +-7 cubes at the hand-offs
function blendAt(pal) {
  const K = KNOT, d = 7, P = K.st[2], B = K.st[3], Ab = K.st[6];
  const stops = [[P - d, pal.k], [P + d, pal.i], [B - d, pal.i], [B + d, pal.a], [Ab - d, pal.a], [Ab + d, pal.k]].map(([s, c]) => [s / K.N, c]);
  return s => ramp(stops, s / K.N);
}
function knotFill(mode, stage) {
  const pal = PAL[stage];
  if (mode === "blend") { const at = blendAt(pal); return (s, face) => faces(at(s))[FIDX[face]]; }
  if (mode === "mono") return (s, face) => MONO[stage][FIDX[face]];
  return (s, face, c) => {
    let L = SEG_LETTER[c.seg];
    if (c.seg === 1 && c.j === KNOT.moves[1][1] && face !== "top") L = "i";   // apex: top stays with the arm
    return faces(pal[L])[FIDX[face]];
  };
}

/* ============================================================ view */
// The isometric drawing turned counter-clockwise by the mean lean of the knot-banner-logo pixel strokes
// (stem and i +13.8 deg, arm +29.4 deg, leg -1.2 deg against isometric), centred on the knot.
const LEAN = 14.0;
const ROT = (() => { const a = LEAN * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return ([x, y]) => [c * x + s * y, -s * x + c * y]; })();
const UNROT = (() => { const a = LEAN * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return ([x, y]) => [c * x - s * y, s * x + c * y]; })();
const CENTRE = (() => {
  const pts = KNOT.cubes.map(c => ROT(proj(c.pos.map(v => v + 0.5))));
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const c = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
  return { c, R: Math.max(...pts.map(p => Math.hypot(p[0] - c[0], p[1] - c[1]))) };
})();
const toScreen = p2 => { const r = ROT(p2); return [r[0] - CENTRE.c[0], r[1] - CENTRE.c[1]]; };
const P = p3 => toScreen(proj(p3));
const DIRS = { x: ROT([K3, 0.5]), y: ROT([-K3, 0.5]), z: ROT([0, -1]) };
// screen point -> 3D point on the plane p[n] = c (used to read the loop position under a hatch stroke)
function onPlane(pt, n, c) {
  const [X, Y] = UNROT([pt[0] + CENTRE.c[0], pt[1] + CENTRE.c[1]]);
  if (n === 2) { const z = c, d = X / K3, s = 2 * (Y + z); return [(s + d) / 2, (s - d) / 2, z]; }
  if (n === 1) { const y = c, x = X / K3 + y; return [x, y, 0.5 * (x + y) - Y]; }
  const x = c, y = x - X / K3; return [x, y, 0.5 * (x + y) - Y];
}
const along = (q0, d, t) => [q0[0] + t * d[0], q0[1] + t * d[1]];
const unit = (a, b) => { const l = Math.hypot(b[0] - a[0], b[1] - a[1]); return [(b[0] - a[0]) / l, (b[1] - a[1]) / l]; };

/* ============================================================ beams as boxes (for line drawing) */
// Consecutive cubes of one segment with consecutive depth keys form one box; drawing the boxes in key
// order is equivalent to drawing the cubes. Where two boxes continue the same flat face, only the shared
// stretch of an edge is cut out; the rest of that edge is still drawn, so every corner closes.
function boxesOf(K) {
  const runs = [];
  for (const c of [...K.cubes].sort((p, q) => p.idx - q.idx)) {
    const r = runs.at(-1);
    if (r && r.seg === c.seg && c.key === r.last - 1) { r.cubes.push(c); r.last = c.key; }
    else runs.push({ seg: c.seg, cubes: [c], last: c.key });
  }
  const boxes = runs.map(r => {
    const cs = r.cubes, f = cs[0];
    const min = [0, 1, 2].map(i => Math.min(...cs.map(c => c.pos[i])));
    const max = [0, 1, 2].map(i => Math.max(...cs.map(c => c.pos[i])) + 1);
    const box = { seg: r.seg, key: f.key, min, max, axis: f.axis, sign: f.sign, omit: f.omit,
      sOf: p => f.idx + (p[f.axis] - (f.pos[f.axis] + 0.5)) * f.sign };
    box.faces = [["top", 2], ["left", 1], ["right", 0]].filter(([name]) => !f.omit.has(name)).map(([name, n]) => {
      const [u, v] = [0, 1, 2].filter(a => a !== n), c = max[n];
      const Pt = (uu, vv) => { const p = [0, 0, 0]; p[n] = c; p[u] = uu; p[v] = vv; return p; };
      const lo = [min[u], min[v]], hi = [max[u], max[v]];
      const edges = [
        { fix: v, val: lo[1], free: u, lo: lo[0], hi: hi[0], a: Pt(lo[0], lo[1]), b: Pt(hi[0], lo[1]) },
        { fix: u, val: hi[0], free: v, lo: lo[1], hi: hi[1], a: Pt(hi[0], lo[1]), b: Pt(hi[0], hi[1]) },
        { fix: v, val: hi[1], free: u, lo: lo[0], hi: hi[0], a: Pt(hi[0], hi[1]), b: Pt(lo[0], hi[1]) },
        { fix: u, val: lo[0], free: v, lo: lo[1], hi: hi[1], a: Pt(lo[0], hi[1]), b: Pt(lo[0], lo[1]) }];
      edges.forEach(e => { e.cuts = []; e.long = e.free === f.axis; });
      return { name, n, c, quad: [Pt(lo[0], lo[1]), Pt(hi[0], lo[1]), Pt(hi[0], hi[1]), Pt(lo[0], hi[1])], edges };
    });
    return box;
  });
  const join = (A, B, shift) => {   // B follows A along the loop; shift moves B into A's frame
    for (const fa of A.faces) for (const fb of B.faces) {
      if (fa.n !== fb.n || Math.abs(fa.c - (fb.c + shift[fb.n])) > 1e-9) continue;
      for (const ea of fa.edges) for (const eb of fb.edges) {
        if (ea.fix !== eb.fix || Math.abs(ea.val - (eb.val + shift[eb.fix])) > 1e-9) continue;
        const lo = Math.max(ea.lo, eb.lo + shift[eb.free]), hi = Math.min(ea.hi, eb.hi + shift[eb.free]);
        if (hi - lo > 1e-9) { ea.cuts.push([lo, hi]); eb.cuts.push([lo - shift[eb.free], hi - shift[eb.free]]); }
      }
    }
  };
  for (let i = 0; i + 1 < boxes.length; i++) join(boxes[i], boxes[i + 1], [0, 0, 0]);
  join(boxes.at(-1), boxes[0], K.cubes.closure);
  // what is left of each edge once the shared stretches are cut out
  for (const box of boxes) for (const f of box.faces) for (const e of f.edges) {
    let parts = [[e.lo, e.hi]];
    for (const [c0, c1] of e.cuts) parts = parts.flatMap(([p0, p1]) => [[p0, Math.min(p1, c0)], [Math.max(p0, c1), p1]]).filter(([p0, p1]) => p1 - p0 > 1e-9);
    const at = t => { const p = [...e.a]; p[e.free] = t; return p; };
    e.pieces = parts.map(([p0, p1]) => [at(p0), at(p1)]);
    e.off = e.pieces.length === 0;
  }
  return boxes;
}
const BOXES = boxesOf(KNOT);

/* ============================================================ A: colour */
function colourArt(mode, stage) {
  const fill = knotFill(mode, stage), out = [];
  for (const c of [...KNOT.cubes].sort((a, b) => a.key - b.key))
    for (const [name, poly, s] of faceStrips(c, mode === "blend" ? 6 : 1))
      out.push({ t: "poly", layer: "art", pts: poly.map(toScreen), fill: fill(s, name, c) });
  return out;
}
function gridLines(style) {   // the three lattice directions through every lattice point
  const out = [], ex = [K3, 0.5], ey = [-K3, 0.5];
  const add = (p2, d) => { const q = toScreen(p2); out.push({ t: "line", layer: "grid", p0: along(q, DIRS[d], -90), p1: along(q, DIRS[d], 90), ...style }); };
  for (let n = -70; n <= 70; n++) { add([n * ey[0], n * ey[1]], "x"); add([n * ex[0], n * ex[1]], "y"); add([n * ex[0], n * ex[1]], "z"); }
  return out;
}

/* ============================================================ B: pencil */
// Colour pencils (`pal` set) take their colours from the blend palette: outlines and hatching are the
// palette colour shifted in lightness, and `wash` is how much of each face's lit colour goes into the
// paper. On dark paper the wash steps run the other way (tops get the most), so tops stay the lightest.
const INK = {
  graphite: { paper: "#F3EFE6", line: "#2C2B29", hatch: "#3A3936", guide: "#59606C", mark: "#B5452B" },
  colour: { paper: "#F5F1E8", guide: "#6A6E78", mark: "#2C2B29",
    pal: "light", lineShift: -0.1, hatchShift: 0, wash: { top: 0.3, left: 0.35, right: 0.45 } },
  "colour-dark": { paper: "#111411", guide: "#7C8580", mark: "#E8E4DA",
    pal: "dark", lineShift: 0.04, hatchShift: -0.12, wash: { top: 0.55, left: 0.38, right: 0.22 } },
  blueprint: { paper: "#123E74", line: "#EEF4FF", hatch: "#D2E3FF", guide: "#8DB6EE", mark: "#FFD37A" },
};
// one hand-drawn stroke: ends that stop short or run on, a slight bow, a little jitter
function stroke(out, A, B, st, rnd, o = {}) {
  const dx = B[0] - A[0], dy = B[1] - A[1], L = Math.hypot(dx, dy);
  if (L < 1e-3) return;
  const ux = dx / L, uy = dy / L, nx = -uy, ny = ux, over = o.over ?? 0, under = o.under ?? 0, jit = o.jit ?? 0.035;
  const s0 = -over * rnd() + under * rnd(), s1 = L + over * rnd() - under * rnd();
  const p = (s, j) => [A[0] + ux * s + nx * j, A[1] + uy * s + ny * j];
  const p0 = p(s0, (rnd() - 0.5) * jit), p1 = p(s1, (rnd() - 0.5) * jit);
  const bow = (rnd() - 0.5) * Math.min(0.14, 0.014 * L);
  const c = [(p0[0] + p1[0]) / 2 + nx * bow, (p0[1] + p1[1]) / 2 + ny * bow];
  out.push({ t: "q", layer: o.layer || "art", p0, c, p1, ...st });
  if (o.twice && rnd() < o.twice) {   // a second, lighter pass
    const e = (rnd() - 0.5) * 0.06;
    out.push({ t: "q", layer: o.layer || "art", p0: [p0[0] + nx * e, p0[1] + ny * e], c: [c[0] + nx * e * 1.5, c[1] + ny * e * 1.5], p1: [p1[0] - nx * e, p1[1] - ny * e], ...st, op: st.op * 0.55 });
  }
}
function clipLine(quad, n, off, dir) {   // the line n.p = off against a convex quad -> [A, B] or null
  let tmin = Infinity, tmax = -Infinity;
  const base = [n[0] * off, n[1] * off];
  for (let i = 0; i < quad.length; i++) {
    const A = quad[i], B = quad[(i + 1) % quad.length];
    const da = n[0] * A[0] + n[1] * A[1] - off, db = n[0] * B[0] + n[1] * B[1] - off;
    if ((da > 0) === (db > 0)) continue;
    const u = da / (da - db), X = [A[0] + (B[0] - A[0]) * u, A[1] + (B[1] - A[1]) * u];
    const t = (X[0] - base[0]) * dir[0] + (X[1] - base[1]) * dir[1];
    tmin = Math.min(tmin, t); tmax = Math.max(tmax, t);
  }
  if (!(tmax > tmin)) return null;
  return [along(base, dir, tmin), along(base, dir, tmax)];
}
// shading as hatching at one hand's angle: tops bare, left faces single hatch, right faces cross-hatched
const HATCH = { top: [], left: [[62, 0.36]], right: [[62, 0.3], [-24, 0.34]] };
function labMix(h1, h2, t) { const a = hex2lab(h1), b = hex2lab(h2); return lab2hex(...a.map((v, i) => v + (b[i] - v) * t)); }
// a box face cut into short pieces along its beam, each with its loop position s (for the colour blend)
function facePieces(box, f, k = 2) {
  const q = f.quad, ax = box.axis, mid = Q => [0, 1, 2].map(i => Q.reduce((m, p) => m + p[i], 0) / Q.length);
  if (ax === f.n) return [[q, box.sOf(mid(q))]];   // the end of a beam
  const lo = Math.min(...q.map(p => p[ax])), hi = Math.max(...q.map(p => p[ax])), n = Math.max(1, Math.round((hi - lo) * k));
  const out = [];
  for (let j = 0; j < n; j++) {
    const a0 = lo + (hi - lo) * j / n, a1 = lo + (hi - lo) * (j + 1) / n;
    const Q = q.map(p => { const r = [...p]; r[ax] = Math.abs(p[ax] - lo) < 1e-9 ? a0 : a1; return r; });
    out.push([Q, box.sOf(mid(Q))]);
  }
  return out;
}
// level: "off", "light" (each long edge runs on a little) or "full" (every edge line across the sheet)
// fill: "blank" (bare paper) or "wash" (colour pencils only)
function pencilArt(ink, level, fill = "blank") {
  const I = INK[ink], rnd = rng(20261227), out = [], colour = !!I.pal;
  const at = blendAt(PAL[I.pal || "light"]);
  const lineCol = s => I.line || cool(at(s), I.lineShift, 1, 0);
  const hatchCol = s => I.hatch || (I.hatchShift ? cool(at(s), I.hatchShift, 1, 0) : at(s));
  const W = { line: 0.085, hatch: 0.045, guide: 0.04 };
  const order = [...BOXES].sort((p, q) => p.key - q.key);
  // 1) construction: every long beam edge, run on past the beam and (faintly) all the way out
  if (level !== "off") for (const box of order) for (const f of box.faces) for (const e of f.edges) {
    if (!e.long || e.off) continue;
    const len = e.hi - e.lo, qa = P(e.a), dd = unit(qa, P(e.b));
    const run = level === "full" ? 3.2 * CENTRE.R : 2 + 3 * rnd();
    stroke(out, along(qa, dd, -run), along(qa, dd, len + run), { col: I.guide, w: W.guide, op: level === "full" ? 0.22 : 0.3 }, rnd, { layer: "guide", jit: 0.02 });
    if (level === "full") {   // a firmer short run-on at both ends, as when the edge was first laid in
      stroke(out, along(qa, dd, -(1.2 + 2 * rnd())), along(qa, dd, len + 1.2 + 2 * rnd()), { col: I.guide, w: W.guide * 1.3, op: 0.32 }, rnd, { layer: "guide", jit: 0.02 });
    }
  }
  // 2) the beams, back to front: paper or washed fill (hides what is behind), hatching, outline
  for (const box of order) for (const f of box.faces) {
    const quad = f.quad.map(P), amt = colour && fill === "wash" ? I.wash[f.name] : 0;
    if (!amt) out.push({ t: "poly", layer: "art", pts: quad, fill: I.paper });
    else for (const [Q, s] of facePieces(box, f)) out.push({ t: "poly", layer: "art", pts: Q.map(P), fill: labMix(I.paper, faces(at(s))[FIDX[f.name]], amt) });
    for (const [deg, sp] of HATCH[f.name]) {
      const th = deg * Math.PI / 180, dir = [Math.cos(th), -Math.sin(th)], n = [-dir[1], dir[0]];
      const ds = quad.map(p => n[0] * p[0] + n[1] * p[1]);
      for (let off = Math.ceil(Math.min(...ds) / sp) * sp; off < Math.max(...ds); off += sp) {
        const seg = clipLine(quad, n, off, dir);
        if (!seg) continue;
        const mid = [(seg[0][0] + seg[1][0]) / 2, (seg[0][1] + seg[1][1]) / 2];
        const s = box.sOf(onPlane(mid, f.n, f.c));
        stroke(out, seg[0], seg[1], { col: hatchCol(s), w: W.hatch, op: colour ? 0.8 : 0.62 }, rnd, { under: 0.12, over: 0.06, jit: 0.03 });
      }
    }
    for (const e of f.edges) for (const [pa, pb] of e.pieces) {
      const st = { w: W.line, op: 0.92 };
      if (colour) { st.grad = [0, 0.25, 0.5, 0.75, 1].map(u => lineCol(box.sOf(pa.map((v, i) => v + (pb[i] - v) * u)))); st.col = st.grad[2]; }
      else st.col = I.line;
      stroke(out, P(pa), P(pb), st, rnd, { over: 0.32, twice: 0.45, jit: 0.04 });
    }
  }
  return out;
}
// the axis tripod in the corner, in "red pencil"
function marks(ink) {
  const I = INK[ink], rnd = rng(7), out = [], R = CENTRE.R, q0 = [-0.78 * R, -0.42 * R];
  for (const ax of ["x", "y", "z"]) {
    stroke(out, q0, along(q0, DIRS[ax], 4.2), { col: I.mark, w: 0.06, op: 0.9 }, rnd, { layer: "mark" });
    out.push({ t: "text", layer: "mark", p: along(q0, DIRS[ax], 5.4), s: ax, col: I.mark, size: 1.5 });
  }
  return out;
}

/* ============================================================ scene -> SVG */
const BG = { dark: "#111318", light: "#F7F7F5" };
const GRID = { dark: "#9aa0ff", light: "#3a3f9a" };
const DEFAULTS = { colour: { mode: "blend", stage: "dark", grid: "off" },
  pencil: { ink: "graphite", level: "light", grid: "off", wobble: "on", fill: "blank", marks: "on" } };

// the primitives, background and frame for one drawing
function scene(kind, options = {}) {
  const S = { ...DEFAULTS[kind], ...options };
  let prims, bg, grid, pad;
  if (kind === "colour") {
    prims = colourArt(S.mode, S.stage); bg = BG[S.stage]; grid = { col: GRID[S.stage], w: 0.06, op: 0.16 }; pad = 2.2;
  } else {
    prims = [...pencilArt(S.ink, S.level, S.fill), ...(S.marks === "on" ? marks(S.ink) : [])]; bg = INK[S.ink].paper; grid = { col: INK[S.ink].guide, w: 0.03, op: 0.18 }; pad = 3;
  }
  const F = frameFor(prims, pad);
  if (S.grid === "on") prims.unshift(...gridLines(grid));
  return { prims, bg, F, wobble: kind === "pencil" && S.wobble === "on" };
}
function frameFor(prims, pad) {
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of prims) if (p.layer === "art") for (const q of p.pts || [p.p0, p.p1]) {
    x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); x1 = Math.max(x1, q[0]); y1 = Math.max(y1, q[1]);
  }
  return { x0: x0 - pad, y0: y0 - pad, w: x1 - x0 + 2 * pad, h: y1 - y0 + 2 * pad };
}

const U = 10;   // SVG user units per lattice unit
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const tag = (name, attrs, body) => {
  const a = Object.entries(attrs).filter(([, v]) => v != null).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
  return body == null ? `<${name}${a}/>` : `<${name}${a}>${body}</${name}>`;
};
const HAND = '"Bradley Hand", "Segoe Print", "Comic Sans MS", cursive';

// one self-contained SVG document; `id` keeps filter ids unique when several sit on one page,
// `root` overrides the root element's attributes (to nest the drawing in another SVG)
function svg(kind, options = {}, id = "kai", root = {}) {
  const { prims, bg, F, wobble } = scene(kind, options);
  const n = v => (+v).toFixed(2), T = p => `${n((p[0] - F.x0) * U)},${n((p[1] - F.y0) * U)}`;
  const W = F.w * U, H = F.h * U, layers = { grid: [], guide: [], art: [], mark: [] };
  for (const p of prims) {
    const g = layers[p.layer || "art"];
    if (p.t === "poly") g.push(tag("path", { d: "M" + p.pts.map(T).join("L") + "Z", fill: p.fill, stroke: p.fill, "stroke-width": 0.35 }));
    else if (p.t === "line") g.push(tag("path", { d: `M${T(p.p0)}L${T(p.p1)}`, fill: "none", stroke: p.col, "stroke-width": n(p.w * U), opacity: p.op }));
    else if (p.t === "q") {
      if (p.grad) {   // colour-pencil outline: the gradient along the stroke, in short pieces
        const k = p.grad.length - 1, B = t => [(1 - t) ** 2 * p.p0[0] + 2 * (1 - t) * t * p.c[0] + t * t * p.p1[0], (1 - t) ** 2 * p.p0[1] + 2 * (1 - t) * t * p.c[1] + t * t * p.p1[1]];
        for (let i = 0; i < k; i++) g.push(tag("path", { d: `M${T(B(i / k))}L${T(B((i + 1) / k))}`, fill: "none", stroke: p.grad[i], "stroke-width": n(p.w * U), opacity: n(p.op) }));
      } else g.push(tag("path", { d: `M${T(p.p0)}Q${T(p.c)} ${T(p.p1)}`, fill: "none", stroke: p.col, "stroke-width": n(p.w * U), opacity: n(p.op) }));
    } else if (p.t === "text") {
      const [x, y] = T(p.p).split(",");
      g.push(tag("text", { x, y, fill: p.col, "font-size": n(p.size * U), "font-family": HAND, "dominant-baseline": "middle" }, esc(p.s)));
    }
  }
  const defs = wobble ? tag("defs", {},
    tag("filter", { id: `${id}-wob`, x: "-5%", y: "-5%", width: "110%", height: "110%" },
      tag("feTurbulence", { type: "fractalNoise", baseFrequency: "0.045", numOctaves: 2, seed: 4, result: "n" }) +
      tag("feDisplacementMap", { in: "SourceGraphic", in2: "n", scale: "2.2", xChannelSelector: "R", yChannelSelector: "G" })) +
    tag("filter", { id: `${id}-grain`, x: 0, y: 0, width: "100%", height: "100%" },
      tag("feTurbulence", { type: "fractalNoise", baseFrequency: "0.9", numOctaves: 2, seed: 9 }) +
      tag("feColorMatrix", { type: "matrix", values: "0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1.4 0.95" }))) : "";
  const groups = Object.entries(layers).filter(([, g]) => g.length).map(([name, g]) =>
    tag("g", { "stroke-linecap": "round", "stroke-linejoin": "round", filter: wobble && name !== "grid" ? `url(#${id}-wob)` : null }, g.join(""))).join("");
  const grain = wobble ? tag("rect", { width: n(W), height: n(H), filter: `url(#${id}-grain)`, opacity: 0.35 }) : "";
  return tag("svg", { xmlns: "http://www.w3.org/2000/svg", viewBox: `0 0 ${n(W)} ${n(H)}`, width: Math.round(W), height: Math.round(H), ...root },
    defs + tag("rect", { width: n(W), height: n(H), fill: bg }) + groups + grain);
}

/* ============================================================ README header */
// the README logo: colour pencil, every face washed, no wobble (so no filters) and no axis labels (so no fonts)
const readmeLogo = theme => ["pencil", { ink: theme === "dark" ? "colour-dark" : "colour", level: "light", fill: "wash", wobble: "off", marks: "off" }];
// terminal window colours; the dark one is the original README header's
const WINDOW = {
  light: { border: "#D9D1BF", bar: "#E8E2D4", title: "#6A665C", name: "#2C2B29", rule: "#A39C8C", tagline: "#3A3936" },
  dark: { border: "#323E3A", bar: "#252A29", title: "#AAB2AF", name: "#F2F4F3", rule: "#66736C", tagline: "#D5DDDA" },
};
// a terminal window on the drawing's paper: the logo where the TUI banner has it, then name, tagline and a prompt
function readmeHeader(theme) {
  const [kind, opts] = readmeLogo(theme), win = WINDOW[theme], pal = PAL[theme], mono = "DejaVu Sans Mono,Consolas,monospace";
  const logo = svg(kind, opts, "kai", { xmlns: null, x: 40, y: 58, width: 320, height: 272 });
  const text = (x, y, size, fill, body, more = {}) => tag("text", { x, y, fill, "font-size": size, ...more }, body);
  const prompt = [pal.k, pal.a, pal.i].map(c => tag("tspan", { fill: c }, "❯")).join("") + tag("tspan", { fill: win.name }, " fix the failing test");
  return tag("svg", { xmlns: "http://www.w3.org/2000/svg", width: 1300, height: 350, viewBox: "0 0 1300 350", role: "img", "aria-labelledby": "title description" },
    tag("title", { id: "title" }, "koding agent") +
    tag("desc", { id: "description" }, "A coding agent written in Python, shown with the KAI knot drawn in colour pencil and an example task: fix the failing test.") +
    tag("rect", { x: 0.5, y: 0.5, width: 1299, height: 349, rx: 8, fill: INK[opts.ink].paper, stroke: win.border }) +
    tag("path", { d: "M8 1h1284a7 7 0 0 1 7 7v36H1V8a7 7 0 0 1 7-7z", fill: win.bar }) +
    [[26, "#ff5f57"], [46, "#febc2e"], [66, "#28c840"]].map(([cx, fill]) => tag("circle", { cx, cy: 22, r: 6, fill })).join("") +
    text(650, 28, 14, win.title, "koding agent", { "text-anchor": "middle", "font-family": mono }) +
    logo +
    tag("g", { "font-family": mono },
      text(389, 130, 43, win.name, "koding agent", { "font-weight": "bold", "letter-spacing": -2 }) +
      tag("path", { d: "M715 96v41", stroke: win.rule, "stroke-width": 1.5 }) +
      text(740, 114, 17, win.tagline, "a coding agent") +
      text(740, 137, 17, win.tagline, "written in Python") +
      text(390, 205, 22, null, prompt) +
      tag("rect", { x: 735, y: 186, width: 12, height: 25, fill: pal.i })));
}

/* ============================================================ exports */
const EXPORTS = {
  "kai-knot-dark.svg": ["colour", { mode: "blend", stage: "dark" }],
  "kai-knot-light.svg": ["colour", { mode: "blend", stage: "light" }],
  "kai-knot-construction.svg": ["colour", { mode: "blend", stage: "dark", grid: "on" }],
  "kai-knot-pencil.svg": ["pencil", { ink: "graphite", level: "light" }],
  "kai-knot-pencil-guides.svg": ["pencil", { ink: "graphite", level: "full" }],
  "kai-knot-readme-light.svg": readmeLogo("light"),
  "kai-knot-readme-dark.svg": readmeLogo("dark"),
};
// the README picks one by colour scheme; relative to this folder
const README_HEADERS = { light: "../images/terminal-header-light.svg", dark: "../images/terminal-header-dark.svg" };

if (typeof module !== "undefined") {
  module.exports = { svg, scene, EXPORTS, DEFAULTS };
  if (require.main === module) {
    const fs = require("fs"), path = require("path");
    for (const [file, [kind, opts]] of Object.entries(EXPORTS)) {
      fs.writeFileSync(path.join(__dirname, file), svg(kind, opts) + "\n");
      console.log("wrote", file);
    }
    for (const [theme, file] of Object.entries(README_HEADERS)) {
      fs.writeFileSync(path.join(__dirname, file), readmeHeader(theme) + "\n");
      console.log("wrote", file);
    }
  }
} else {
  globalThis.KaiKnot = { svg, scene, EXPORTS, DEFAULTS };
}
