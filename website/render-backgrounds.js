// Render widescreen backgrounds using the same artwork and colours as the website.
"use strict";

const fs = require("fs"), path = require("path");
const { scene, svg } = require("../docs/logo/kai-knot.js");
const { DRAWING, INKS } = require("./construction.js");

const out = path.join(__dirname, "../docs/images");
for (const [scheme, ink] of Object.entries(INKS)) {
  const options = { ...DRAWING, ink };
  const { bg, F } = scene("pencil", options);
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
  const bannerScale = 500 / (F.w * 10);
  const bannerY = (480 - F.h * 10 * bannerScale) / 2;
  const linkedin = `<svg xmlns="http://www.w3.org/2000/svg" width="1584" height="396" viewBox="0 0 1920 480">
<title>Koding agent ${scheme} LinkedIn profile banner</title>
<rect width="1920" height="480" fill="${bg}"/>
<defs><clipPath id="sheet"><rect x="28" y="28" width="1864" height="424"/></clipPath></defs>
<g clip-path="url(#sheet)"><g transform="translate(1320 ${bannerY}) scale(${bannerScale})">${match[1]}</g></g>
<rect x="28.5" y="28.5" width="1863" height="423" fill="none" stroke="${border}"/>
</svg>
`;
  fs.writeFileSync(path.join(out, `background-linkedin-${scheme}.svg`), linkedin);
}
