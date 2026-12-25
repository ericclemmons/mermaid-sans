# How to write a program that runs inside a font

Everything here was learned by building Mermaid Sans and measuring them in Chrome 159, Chromium 161,
Firefox 162 and Safari's WebKit 27 in December 2026.

## The machine

A font can carry a list of substitution rules (`GSUB`). A shaper such as HarfBuzz applies them to a line of text, one
*lookup* after another. That's enough to compute with:

- **The tape** is the line of text, as glyphs.
- **A pass** is one lookup. It goes over the tape once, left to right, and sees what it has already changed. So one
  pass is a state machine that can carry something from one end of the line to the other. `rsub` goes right to left.
- **A register** is an invisible, zero-width mark glyph that a rule puts next to a letter: `n.u` is unset, `n.3` holds 3.
- **`see=`** tells a pass which registers it may look at (a *mark filtering set*). All others are skipped, so two
  registers that are far apart in the text can be neighbours.
- **Movement** is cursive attachment (`GPOS`): a chain of glyphs, each of which starts where the last one ended. An
  invisible *mover* carries the pen anywhere, a `bk` glyph without anchors ends the chain.
- **Colour** is `COLR` version 0 with `CPAL`. Safari doesn't draw version 1.

`src/fontvm.py` has the machine, `src/compiler.py` turns its rules into tables. A small complete program:

```python
from fontvm import *

vm = VM("Counter", palettes={"light": {"hot": "#ee1111"}})   # the sixth a in a line is red
a, n = vm.g("a"), vm.reg("n", range(10))                      # n.u, n.0 ... n.9
red = vm.glyph("red", adv=vm.w(a), paint=[(vm.outline("a"), "hot")])
vm.lookup("insert", f"sub {a} by {a} n.u;")                   # a register after every a
vm.lookup("count", [f"sub n.{i} n.u' by n.{i + 1};" for i in range(9)] + ["sub n.u' by n.0;"], see=n.all)
vm.lookup("show", f"sub {a}' n.5 by {red};", see=n.all, letters=True)
vm.save("fonts/Counter")
```

The program runs in the `ccmp` feature, which nothing switches off: not letter-spacing, not
`font-variant-ligatures: none`, not an editor with ligatures disabled.

## What it costs

Shapers limit the work one line of text may cause. When it's used up, the rest of the program is skipped **without
any error**, and what you see is a half-finished drawing.

| HarfBuzz | in | limit |
| --- | --- | --- |
| up to 11.4.0 | Obsidian | 1,024 steps per character, at least 16,384. Skipped glyphs are free |
| 11.4.5 to 15.1.0 | Chrome 159, Firefox 162 | 4,096 per character, at least 65,536. Every glyph a rule skips counts |
| 15.2.0 (November 2026) | next | 65,536 per character, at least 524,288 |

Measure with the middle one: `sh tools/build_meter.sh` once, then `python tools/cost.py fonts/X.ttf "text"`. Python's
`uharfbuzz` may be a different version, so a text that works there can still fail in Chrome.

- A pass costs about one attempt per glyph it could change. Each attempt walks to the next visible register, and every
  glyph on the way counts. So what matters is *how many rules look before one fits*, times *how far apart things are*.
- A pass whose changing glyphs aren't in the text costs nothing. Make the rare thing the one that changes.
- `flat=True`: the glyphs before the marked one become part of the match, so the first of them picks the rule. Not for
  passes that hand a value on from register to register. With `|` in the rule the match starts there.
- `far=True`: don't expand one rule into several. For passes whose registers are far apart.
- Put the likeliest value first, and an `ignore` for what nearly always happens before everything else.
- Remove what has been read as early as possible. Every later pass has to walk past it.

Hard limits: 65,535 glyphs, 16,383 subtables in all of `GSUB` (above that browsers drop the whole table; `save` checks),
64 glyphs per rule, 16-bit coordinates (`units=500` reaches 65 em), and Safari gives up when one typed character
has become more than 128 glyphs.

## What goes wrong

- A pass only sees the *nearest* visible register. Every register that could sit in between has to be in `see`, or a
  rule matches across it.
- If a pass changes a register into something else, that has to be in `see` too when later matches must notice it.
- "Change only the first one" needs `ignore sub [done todo] todo';` before the rule.
- In an `ignore` rule the marked glyph has to be where the real rule's first marked glyph is.

## Browsers

- **What's one run:** text in one element, on one line. `<br>`, a new block, a kept newline or a character the font
  doesn't have (emoji!) all end it, and nothing gets across. With `white-space: nowrap` a newline is a space, so a
  whole block of source can be one run. Safari also ends a run at every inline element and at double newlines.
- **Spaces:** Safari gives each typed space the font's space width, whatever the rules say. `quiet_spaces()`, called
  last, makes the space zero wide and lets the letter before it carry the gap.
- **Firefox** shapes word by word unless a rule mentions the space. It also paints colour glyphs before plain ones, so
  fills should be see-through and nothing should rely on covering something else.
- **Chromium** rounds each glyph's height to whole pixels, so pieces of a line should overlap a little.
- **The paint rule:** Chrome 159 paints every glyph of 256 device pixels or more *after* all the smaller ones, whatever
  their order in the text. On a 2x screen that's anything 128 CSS pixels wide or tall. A solid box that size hides the
  words on it. Use see-through fills, outlines, or a box with a real hole where the words go. Playwright's Chromium 161
  doesn't show the problem, the installed Chrome does.
- **VS Code** writes every space as U+00A0, and places the caret by letter width: keep the typed text's widths, or set
  `"editor.disableMonospaceOptimizations": true`.
- A drawing that's taller than its line needs room: `line-height`, or a fixed height on the block.
- The font's width estimate inside `width: fit-content` is wrong in Safari. Use a block with a width.
- What you copy, search and what a screen reader hears stays the text you typed.

## Checks before believing any of it

1. Compare with an ordinary program on thousands of random inputs (`tests/fuzz.py` does this for diagrams).
2. Type it: shape every prefix of a text, as every keystroke is one.
3. Feed it ordinary prose. It should stay ordinary.
4. Measure the work limit with `tools/cost.py` on the longest text you mean to support.
5. Look at it in all browsers, light and dark, in a paragraph and in a textarea.

## Learned later

- Safari's limit is on the whole run: at most 128 glyphs per typed character on average. One contextual rule may not put more than 63 extra glyphs in, or Safari applies it again to its own output.
- Collapsed white space (indents, blank lines, double spaces) ends a run in Safari. Clean the text first, as `site/index.html` does.
- HarfBuzz walks backtrack glyphs again for every rule, but lookahead only once. Put the likely values first, and a visible glyph at each end of the text so that failed searches stop there.

## Glyph numbers

HarfBuzz before 15.1, so Chrome before 159, keeps a small cache of which glyphs a rule with classes starts from, and
forgets the top bit of the glyph's number in it. So looking up glyph 40,000 changes the answer for glyph 7,232, and boxes
go missing. A font with more than 32,768 glyphs has to give the ones its rules start from the last 32,768 numbers.
`save` does that and `tests/numbers_test.py` checks it. A new `uharfbuzz` doesn't show the problem, so look at the page in
an older Chrome too.

## Two programs in one font

- The sequence program runs first and gives up its registers if the text isn't a sequence diagram. The flowchart program then leaves alone what starts with `sequenceDiagram`.
- They only just fit: 65,083 of 65,535 glyphs. That's why sequence diagrams know fewer letters than flowcharts. Text with one of the others stays text.
- `GSUB` finds its lookups with 16-bit offsets, which is too little for this many. `pack()` in `src/compiler.py` places the tables itself, and swaps that would need too many rules go through an extra glyph in between (`via.*`).
- A box's colour is read digit by digit from `fill:#...` into registers, and the nearest of the palette is looked up from those. Every pass that paints begins with a rule for the usual case, no colour, or large diagrams reach the work limit.
