// Render widescreen backgrounds using the same artwork and colours as the website.
"use strict";

const fs = require("fs"), path = require("path");
const { scene, svg } = require("../docs/logo/kai-knot.js");
const { DRAWING, INKS } = require("./construction.js");

const out = path.join(__dirname, "../docs/images");
for (const [scheme, ink] of Object.entries(INKS)) {
  const options = { ...DRAWING, ink };
  const { bg, F, prims } = scene("pencil", options);
  const drawing = svg("pencil", options);
  const match = drawing.match(/^<svg [^>]+><rect [^>]+\/>([\s\S]*)<\/svg>$/);
  if (!match) throw new Error("Unexpected SVG output from kai-knot.js");

  // Match the desktop sheet: a 28px frame and the drawing in the right column.
  const scale = 985 / (F.w * 10);
  const border = scheme === "dark" ? "#7C8580" : "#2C2B29";
  const background = `<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
<title>Koding agent ${scheme} background</title>
<rect width="1920" height="1080" fill="${bg}"/>
<defs><clipPath id="sheet"><rect x="28" y="28" width="1864" height="1024"/></clipPath></defs>
<g clip-path="url(#sheet)"><g transform="translate(843 120) scale(${scale})">${match[1]}</g></g>
<rect x="28.5" y="28.5" width="1863" height="1023" fill="none" stroke="${border}"/>
</svg>
`;
  fs.writeFileSync(path.join(out, `background-${scheme}.svg`), background);
  // LinkedIn shows the banner small and covers its bottom left with the profile photo: a large
  // drawing near the middle, no frame, and heavier lines so they survive the downscaling.
  const art = prims.filter(p => p.layer === "art").flatMap(p => p.pts || [p.p0, p.p1]);
  const xs = art.map(p => (p[0] - F.x0) * 10), ys = art.map(p => (p[1] - F.y0) * 10);
  const bannerScale = 340 / (Math.max(...ys) - Math.min(...ys));
  const bannerX = 880 - bannerScale * (Math.min(...xs) + Math.max(...xs)) / 2;
  const bannerY = 198 - bannerScale * (Math.min(...ys) + Math.max(...ys)) / 2;
  const bold = match[1].replace(/stroke-width="([\d.]+)"/g, (_, width) => `stroke-width="${(width * 1.6).toFixed(2)}"`);
  const linkedin = `<svg xmlns="http://www.w3.org/2000/svg" width="1584" height="396" viewBox="0 0 1584 396">
<title>Koding agent ${scheme} LinkedIn profile banner</title>
<rect width="1584" height="396" fill="${bg}"/>
<g transform="translate(${bannerX} ${bannerY}) scale(${bannerScale})">${bold}</g>
</svg>
`;
  fs.writeFileSync(path.join(out, `background-linkedin-${scheme}.svg`), linkedin);
}
