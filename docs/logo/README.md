# KAI impossible knot

The KAI knot from the start-up banner, redrawn as one closed square beam that
cannot exist in 3D. It is built on an isometric lattice, turned 14°
counter-clockwise to match the angle of the banner's pixel logo.

| File | What it is |
| --- | --- |
| `kai-knot.js` | Generator: geometry, colours and both drawing styles (A: colour, B: pencil). No dependencies. |
| `index.html` | Interactive page with both styles and their options, drawn live by `kai-knot.js`. Open it in a browser. |
| `../images/terminal-header-light.svg`, `../images/terminal-header-dark.svg` | The README header: a terminal window on the drawing's paper with B in colour pencil, every face washed, no wobble and no axes. The README shows the one matching the reader's colour scheme. |

Regenerate the README headers after changing the generator:

```sh
node docs/logo/kai-knot.js
```

Other drawings are not kept as files; render them with `svg()` from
`kai-knot.js` when needed, for example
`node -e 'console.log(require("./docs/logo/kai-knot.js").svg("colour", { stage: "dark" }))'`. The pencil drawing's paper wobble is an
SVG filter and its axis labels use a handwriting font (Bradley Hand, falling
back to other cursive fonts), so those can look slightly different between
viewers. The README header uses neither, so it renders the same everywhere.
