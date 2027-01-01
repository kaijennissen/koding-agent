// Draws the logo on the page as a colour-pencil construction drawing, one stroke at a time.
//
// The strokes come from the logo generator, KaiKnot.scene() in docs/logo/kai-knot.js, which the Pages workflow copies
// next to this file. The drawing runs in stages:
//   1  construction lines, one lattice direction at a time, each swept across the sheet
//   2  every beam outline, back to front, hidden lines included
//   3  the hatching
//   4  the wash, which covers the hidden lines as it lands
// With prefers-reduced-motion the drawing starts finished.
//
// Loaded in Node, the file only exports the drawing's options, so render-fallback.js can draw the
// same logo, finished, for visitors without JavaScript.
"use strict";

const DRAWING = { level: "full", fill: "wash", wobble: "off", marks: "off" };   // KaiKnot pencil options
const INKS = { light: "colour", dark: "colour-dark" };                           // pencil ink per colour scheme

if (typeof document === "undefined") module.exports = { DRAWING, INKS };
else (() => {
  // Stretches the whole drawing; 1 is about 23 s. Try other speeds with ?tempo=1.5
  const tempo = Number(new URLSearchParams(location.search).get("tempo"));
  const TEMPO = Number.isFinite(tempo) && tempo > 0 ? tempo : 1;   // animate() throws on a negative duration
  const LATTICE = [104, 44, 164];   // the logo's edge directions in degrees, in drawing order
  const NS = "http://www.w3.org/2000/svg", U = 10;   // U: SVG units per lattice unit, as in kai-knot.js

  const figure = document.getElementById("drawing");
  const dark = matchMedia("(prefers-color-scheme: dark)"), reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let drawing = null;

  const lineAngle = p => ((Math.atan2(p.p0[1] - p.p1[1], p.p1[0] - p.p0[0]) * 180 / Math.PI) % 180 + 180) % 180;
  const gap = (a, b) => Math.min(Math.abs(a - b), 180 - Math.abs(a - b));
  const axisOf = p => LATTICE.reduce((best, deg, i) => gap(lineAngle(p), deg) < gap(lineAngle(p), LATTICE[best]) ? i : best, 0);

  // Builds the SVG and the schedule: one [element, kind, start, duration, opacity] per path.
  function build(ink) {
    const { prims, F, bg } = KaiKnot.scene("pencil", { ...DRAWING, ink });
    const at = p => `${((p[0] - F.x0) * U).toFixed(2)},${((p[1] - F.y0) * U).toFixed(2)}`;
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${(F.w * U).toFixed(2)} ${(F.h * U).toFixed(2)}`);
    svg.setAttribute("aria-hidden", "true");
    const group = () => { const g = svg.appendChild(document.createElementNS(NS, "g")); g.setAttribute("stroke-linecap", "round"); g.setAttribute("stroke-linejoin", "round"); return g; };
    const path = (parent, d, attrs) => { const e = parent.appendChild(document.createElementNS(NS, "path")); e.setAttribute("d", d); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
    // a pencil stroke as SVG paths; a colour-pencil outline comes in pieces along its gradient
    const pieces = p => {
      if (!p.grad) return [[`M${at(p.p0)}Q${at(p.c)} ${at(p.p1)}`, p.col]];
      const k = p.grad.length - 1, B = t => [0, 1].map(i => (1 - t) ** 2 * p.p0[i] + 2 * (1 - t) * t * p.c[i] + t * t * p.p1[i]);
      return p.grad.slice(0, k).map((col, i) => [`M${at(B(i / k))}L${at(B((i + 1) / k))}`, col]);
    };
    const stroke = (parent, p, [d, col]) => path(parent, d, { fill: "none", stroke: col, "stroke-width": (p.w * U).toFixed(2), pathLength: 1, "stroke-dasharray": "1 1" });

    // the generator emits the guides first, then each beam face back to front: wash pieces, hatching, outline
    const guides = [], faces = [];
    let prevPoly = false;
    for (const p of prims) {
      if (p.layer === "guide") guides.push(p);
      else { if (p.t === "poly" && !prevPoly) faces.push([]); faces.at(-1).push(p); prevPoly = p.t === "poly"; }
    }

    const plan = [];
    // 1: construction lines
    const AXIS_EVERY = 1700, AXIS_SWEEP = 1300, LINE = 1100, guideLayer = group();
    LATTICE.forEach((deg, ai) => {
      const r = deg * Math.PI / 180, n = [Math.sin(r), Math.cos(r)];   // screen normal of this direction
      const offset = p => n[0] * p.p0[0] + n[1] * p.p0[1];
      const lines = guides.filter(p => axisOf(p) === ai).sort((a, b) => offset(a) - offset(b));
      const start = ai * AXIS_EVERY;
      lines.forEach((p, i) => pieces(p).forEach(piece =>
        plan.push([stroke(guideLayer, p, piece), "line", start + (lines.length > 1 ? i / (lines.length - 1) : 0) * AXIS_SWEEP, LINE, p.op])));
    });
    // 2-4: outlines, hatching, wash; every pass back to front, each after a pause
    const outlines = (LATTICE.length - 1) * AXIS_EVERY + AXIS_SWEEP + LINE + 700;
    const hatching = outlines + faces.length * 200 + 1100, wash = hatching + faces.length * 220 + 900;
    const beamLayer = group();
    faces.forEach((face, fi) => {
      let edge = 0, hatch = 0;
      for (const p of face) {
        if (p.t === "poly") {
          const e = path(beamLayer, "M" + p.pts.map(at).join("L") + "Z", { fill: p.fill, stroke: p.fill, "stroke-width": 0.35 });
          plan.push([e, "fill", wash + fi * 150, 900, 1]);
        } else if (p.layer === "art" && p.w > 0.07) {   // outline: edge after edge, each drawn along its pieces
          const ps = pieces(p), start = outlines + fi * 200 + (edge++) * 110, each = 260 / ps.length;
          ps.forEach((piece, k) => plan.push([stroke(beamLayer, p, piece), "line", start + k * each, each + 30, p.op]));
        } else {                                          // hatching sweeps across the face
          pieces(p).forEach(piece => plan.push([stroke(beamLayer, p, piece), "line", hatching + fi * 220 + (hatch++) * 11, 300, p.op]));
        }
      }
    });

    const animations = plan.map(([e, kind, start, duration, opacity]) => e.animate(
      kind === "fill" ? [{ opacity: 0 }, { opacity: 1 }]
                      : [{ strokeDashoffset: 1, opacity: 0 }, { opacity, offset: 0.04 }, { strokeDashoffset: 0, opacity }],
      { delay: start * TEMPO, duration: duration * TEMPO, fill: "both", easing: kind === "fill" ? "ease-out" : "cubic-bezier(.3,.1,.3,1)" }));
    const total = Math.max(...plan.map(([, , start, duration]) => start + duration)) * TEMPO;
    return { svg, bg, animations, total };
  }

  const finish = () => drawing.animations.forEach(a => { a.pause(); a.currentTime = drawing.total; });
  function render(animate) {
    drawing?.animations.forEach(a => a.cancel());
    drawing = build(dark.matches ? INKS.dark : INKS.light);
    document.documentElement.style.setProperty("--paper", drawing.bg);
    figure.replaceChildren(drawing.svg);
    if (!animate) finish();
  }

  dark.addEventListener("change", () => render(false));   // a scheme switch redraws finished, without replaying
  render(!reduce.matches);
})();
