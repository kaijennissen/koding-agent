// Renders the finished drawing as logo-light.svg and logo-dark.svg, the page's fallback for visitors
// without JavaScript: the same logo construction.js animates, from the same options. The Pages
// workflow runs it from the repository root:
//   node website/render-fallback.js <site directory>
"use strict";

const fs = require("fs"), path = require("path");
const { svg } = require("../docs/logo/kai-knot.js");
const { DRAWING, INKS } = require("./construction.js");

const [site] = process.argv.slice(2);
if (!site) throw new Error("usage: node website/render-fallback.js <site directory>");

// The construction lines run on past the drawing, across the sheet, but an <img> is clipped to its
// viewBox. So the canvas grows by one drawing width on every side and loses its paper background (the
// page shows through); index.html sizes and offsets the image by the same amount.
for (const [scheme, ink] of Object.entries(INKS)) {
  const drawing = svg("pencil", { ...DRAWING, ink });
  const [, w, h] = drawing.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/).map(Number);
  const [W, H] = [3 * w, h + 2 * w];
  const widened = drawing.replace(/viewBox="[^"]+" width="\d+" height="\d+"/,
    `viewBox="${-w} ${-w} ${W.toFixed(2)} ${H.toFixed(2)}" width="${Math.round(W)}" height="${Math.round(H)}"`);
  const bare = widened.replace(/<rect width="[\d.]+" height="[\d.]+" fill="#[0-9A-Fa-f]{6}"\/>/, "");
  if (widened === drawing || bare === widened) throw new Error("svg() in kai-knot.js no longer has the expected root and background");
  fs.writeFileSync(path.join(site, `logo-${scheme}.svg`), bare + "\n");
  console.log("wrote", `logo-${scheme}.svg`);
}
