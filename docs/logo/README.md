# KAI impossible knot

The KAI knot from the start-up banner, redrawn as one closed square beam that
cannot exist in 3D. It is built on an isometric lattice, turned 14°
counter-clockwise to match the angle of the banner's pixel logo.

| File | What it is |
| --- | --- |
| `kai-knot.js` | Generator: geometry, colours and both drawing styles (A: colour, B: pencil). No dependencies. |
| `index.html` | Interactive page with both styles and their options, drawn live by `kai-knot.js`. Open it in a browser. |
| `../images/terminal-header-light.svg`, `../images/terminal-header-dark.svg` | The README header: a terminal window on the drawing's paper with B in colour pencil, every face washed, no wobble and no axes. The README shows the one matching the reader's colour scheme. |
| `../images/background-{light,dark}.{svg,png}` | 16:9 website-inspired backgrounds, with room for content on the left. PNGs are 1920 × 1080. |
| `../images/background-linkedin-{light,dark}.{svg,png}` | 4:1 LinkedIn personal profile banners: the complete logo near the middle, with bolder lines and no frame. PNGs are 1584 × 396. |

Regenerate the README headers after changing the generator:

```sh
node docs/logo/kai-knot.js
```

Regenerate the backgrounds after changing the website drawing or its generator:

```sh
node website/render-backgrounds.js
```

The SVGs scale without losing quality and work in many slide applications. The
PNGs are ready for use where SVG is unsupported, such as LinkedIn. When updating
the SVGs, export the slide PNGs again at 1920 × 1080 and the LinkedIn PNGs at
1584 × 396. Other LinkedIn placements may require different dimensions.

Other drawings can be rendered with `svg()` from
`kai-knot.js` when needed, for example
`node -e 'console.log(require("./docs/logo/kai-knot.js").svg("colour", { stage: "dark" }))'`. The pencil drawing's paper wobble is an
SVG filter and its axis labels use a handwriting font (Bradley Hand, falling
back to other cursive fonts), so those can look slightly different between
viewers. The README header uses neither, so it renders the same everywhere.
