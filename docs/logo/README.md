# KAI impossible knot

The KAI knot from the start-up banner, redrawn as one closed square beam that
cannot exist in 3D. It is built on an isometric lattice, turned 14°
counter-clockwise to match the angle of the banner's pixel logo.

| File | What it is |
| --- | --- |
| `kai-knot.js` | Generator: geometry, colours and both drawing styles. No dependencies. |
| `index.html` | Interactive page with both styles and their options. Open it in a browser. |
| `kai-knot-dark.svg`, `kai-knot-light.svg` | A: colour, blend, on dark and light. |
| `kai-knot-construction.svg` | A with the isometric construction grid. |
| `kai-knot-pencil.svg` | B: graphite pencil construction drawing, edges run on. |
| `kai-knot-pencil-guides.svg` | B with every edge line extended across the sheet. |
| `kai-knot-readme-light.svg`, `kai-knot-readme-dark.svg` | B in colour pencil on light and dark paper, every face washed, no wobble and no axes: the README logo. |
| `../images/terminal-header-light.svg`, `../images/terminal-header-dark.svg` | The README header: a terminal window on the drawing's paper with the README logo. The README shows the one matching the reader's colour scheme. |

Regenerate the SVG files, including the README header, after changing the
generator:

```sh
node docs/logo/kai-knot.js
```

The pencil drawings use an SVG filter for the paper wobble, and a
handwriting font (Bradley Hand, falling back to other cursive fonts) for the
axis labels, so they can look slightly different between viewers. The README
logo uses neither, so it renders the same everywhere.
