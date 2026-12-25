# Mermaid Sans

Type [Mermaid](https://mermaid.js.org) text and the font draws the diagram. There's no renderer and no SVG: the font
file reads the text, works out the layout and draws boxes and arrows, in any browser.

![Mermaid text on the left, and the same text set in Mermaid Sans on the right: a flowchart](docs/screenshot.png)

It's a prototype. It reads two of Mermaid's diagram types, flowcharts and sequence diagrams, up to a fixed size.

## Use it

Take [`fonts/MermaidSans.woff2`](fonts/MermaidSans.woff2) (803 kB).

```html
<style>
@font-face {
  font-family: "Mermaid Sans";
  src: url(MermaidSans.woff2) format("woff2");
}
.diagram {
  font: 16px/1.5 "Mermaid Sans";
  white-space: nowrap;
  min-height: 18em;
}
</style>

<div class="diagram">
flowchart TD
A[Write text] --> B{Font loaded?}
B -->|yes| C([Diagram])
B -->|no| D[Still readable]
</div>
```

- Keep the whole diagram in one element, without tags inside. `white-space: nowrap` joins its lines.
- Leave out indents and blank lines, or Safari stops at the first one. In JavaScript:
  `text.trim().replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n')`
- Reserve the height. A page doesn't know how far down a font draws.
- Write a line break in a label as `&lt;br/&gt;`, so that it stays text.

What you select, copy and search is still the text you typed.

## Limits

Flowcharts:

- Up to 24 boxes, 12 ranks deep and 7 across.
- Subgraphs are colours with a key below, not frames around their boxes.
- A `fill` from `style`, `classDef`, `class` or `:::` becomes the nearest of eight colours or grey. Other styles are
  ignored. A subgraph with a `fill` of its own that arrows point to may lose its name in the key.
- `BT` is drawn like `TD`, and `RL` like `LR`.
- Text that starts with a box and an arrow, such as `x --> y`, is drawn even without a `flowchart` line.

Sequence diagrams:

- Up to 10 participants and 51 messages, and four blocks inside each other.
- Activation bars and boxes around participants aren't drawn.
- A participant can't be called `as`.

Both:

- Latin letters only. An emoji, or a letter from another script, comes from another font and cuts the diagram in two.
- Browsers limit the work one line of text may cause. A very large diagram can reach that, and is left unfinished.

[Pele](https://github.com/obsidianmd/pele) is a small renderer for every diagram type built into Mermaid 12.1, and the
reason this font exists. If you can run JavaScript, you probably want Pele.

## Build

```sh
pip install -r requirements.txt
python build.py
```

It takes about a minute, writes `fonts/` and the two fonts in `site/`, and gives the same bytes every time.

## Test

```sh
python tests/fuzz.py 1500 1            # random flowcharts, against an ordinary layout program
python tests/colour_test.py 1500 1     # random fills and classes
python tests/plain_test.py             # prose stays prose
python tests/numbers_test.py           # glyph numbers that Chrome before 159 can handle
sh tools/build_meter.sh                # once: downloads and builds HarfBuzz with a work counter
python tests/sequence_test.py 4000 1   # random sequence diagrams, against an ordinary program
```

The last number is the seed.

## How it works

A font can hold rules that swap one glyph for others, and a browser applies them in order to a whole line of text.
Mermaid Sans has 3,106 such passes. They tag each letter, number the names, keep ranks and widths in invisible
glyphs, and turn those into boxes, arrows and moves of the pen. [NOTES.md](NOTES.md) has the details.

| | |
| --- | --- |
| `src/mermaid.py` | flowcharts |
| `src/sequence.py` | sequence diagrams |
| `src/fontvm.py`, `src/compiler.py` | the machine they run on, and what turns its rules into font tables |
| `tests/`, `tools/` | checks, and a meter for the shaper's work |
| `site/` | the website, plain files |

## Website

`site/` is served by Cloudflare Workers as static files. Open `site/index.html` to see it locally.

```sh
npm install
npm run check    # a dry run
npm run deploy
```

## Licences

The code is [MIT](LICENSE). The fonts are under the [SIL Open Font License 1.1](OFL.txt); their letters are
[Geist](https://github.com/vercel/geist-font)'s, by Vercel and basement.studio.

Not affiliated with or endorsed by Mermaid, Pele or Vercel.
