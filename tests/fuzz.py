"""Draws random diagrams with the font and compares where everything ends up with reference.py.

    python tests/fuzz.py [how many] [seed]
"""

import math
import random
import re
import sys
from collections import Counter
from pathlib import Path

import uharfbuzz as hb

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "src")]
import mermaid as M
from reference import TooBig, layout, spots

FONT = Path(__file__).resolve().parent.parent / "fonts" / "MermaidSans.ttf"
font = hb.Font(hb.Face(hb.Blob.from_file_path(str(FONT))))
SCALE = 1000 / font.face.upem
names = [font.glyph_to_string(i) for i in range(font.face.glyph_count)]


def draw(text):
    """[(glyph, x, y)] in thousandths, and the width of the whole."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    out, pen = [], 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        out.append((names[info.codepoint], (pen + pos.x_offset) * SCALE, pos.y_offset * SCALE))
        pen += pos.x_advance
    return out, pen * SCALE


def subgraphs(glyphs):
    """Take the list of subgraphs out: the other glyphs, {number: (title, x, y)} and {what a box says: number}"""
    rest, titles, boxes, now, box = [], {}, {}, None, None
    for g, x, y in glyphs:
        kind, *more = g.split(".")
        if kind == "sw":
            now = [int(more[0]), "", x, y]
        elif g == "bk":
            if now:
                titles[now[0]] = (" ".join(now[1].split()), now[2] + int(M.KEY_INDENT * int(level)), now[3])
            if box:
                boxes[" ".join(box[1].split())] = box[0]
            now = box = None
        elif now and kind in ("E", "E_"):
            now[1] += said(g)
            continue
        elif kind == "box":
            box = [int(more[2][1:]) if len(more) > 2 else 0, ""]
        elif box and kind in ("L", "L_"):
            box[1] += said(g)
        if kind == "sw":
            level = more[1]
        if now is None:
            if g.startswith("box.") and len(more) > 2:
                g = g.rsplit(".", 1)[0]
            rest.append((g, x, y))
    return rest, titles, boxes


def check_subgraphs(text, groups, labels):
    """groups: {title: what the boxes in it say}, labels: what they all say. Each group has a colour, and the list says whose it is."""
    _, titles, colours = subgraphs(draw(text)[0])
    names = {n: t for n, (t, _, _) in titles.items()}
    boxes = {t: n for t, n in colours.items() if n and n not in names}  # an arrow goes to this one, so its title is in a box
    names |= {n: t for t, n in boxes.items() if t in groups}
    wrong = []
    if sorted(t for t in names.values()) != sorted(groups):
        wrong.append(("titles", f"{sorted(names.values())} instead of {sorted(groups)}"))
    for title, inside in groups.items():
        for box in inside:
            if names.get(colours.get(box)) != title:
                wrong.append(("group", f"{box} is in {names.get(colours.get(box))} instead of {title}"))
    outside = set(labels) - {box for inside in groups.values() for box in inside} - set(groups)
    wrong += [("group", f"{box} is in {names.get(colours[box], colours[box])} instead of none") for box in sorted(outside) if colours.get(box)]
    return wrong


def said(g):
    letter = g.split(".", 1)[1]
    return (" " if letter[2:].isdigit() else letters[letter].strip()) + (" " if g[1] == "_" else "")


def diagram(rng):
    n = rng.randint(2, 10)
    ids = rng.sample(["A", "B", "C", "D", "E", "F", "G", "H", "db", "kv2", "api", "Worker", "q_1", "x9", "end1", "Zed"], n)
    labels = {x: rng.choice([None, None, "ab", "Some words", "A longer label here", "x"]) for x in ids}
    style = rng.random()
    edges = []
    for i in range(1, n):
        edges.append((ids[rng.randrange(i)] if style < .7 else ids[i - 1], ids[i]))
    for _ in range(rng.randint(0, 4)):
        a, b = rng.sample(range(n), 2)
        if style < .5 and a > b:
            a, b = b, a
        edges.append((ids[a], ids[b]))
    if style > .8:
        rng.shuffle(edges)
    edges = list(dict.fromkeys(edges))[:16]
    order, seen, lines, words = [], set(), [], []

    def say(x):
        if x not in order:
            order.append(x)
        if labels[x] and x not in seen:
            seen.add(x)
            return f"{x}[{labels[x]}]"
        return x

    lists, plain, edges = rng.random() < .3, edges, []
    while plain:
        (a, b), *plain = plain
        sources, targets = [a], [b]
        if lists and rng.random() < .5:  # A & B --> C & D
            sources = [a, *rng.sample([x for x in ids[:n] if x not in (a, b)], min(n - 2, rng.choice([0, 0, 1, 2])))]
            targets = [b, *rng.sample([x for x in ids[:n] if x not in (*sources, b)], min(max(0, n - 1 - len(sources)), rng.choice([0, 1, 1, 2])))]
        new = [(x, y) for y in targets for x in reversed(sources)]  # the way the font goes through them
        if set(new) & set(edges) or len(edges) + len(new) > 16:
            continue
        said = " & ".join(map(say, sources)), " & ".join(map(say, targets))
        word = rng.choice([None, None, "yes", "a word"] if n % 3 else [None, "no", "if they all passed", "a label that is a good deal longer than most of the others are"])
        words += [None] * len(new)
        words[len(edges) + len(sources) - 1] = word  # the last arrow to the first of them has the label
        edges += new
        lines.append(f"{said[0]} {rng.choice(['-->', '==>', '-.->', '---'])}{'|' + word + '|' if word else ''} {said[1]}")
    down = rng.random() < .5
    text = rng.choice(["flowchart ", "graph "]) + ("TD" if down else "LR") + " " + rng.choice([" ", "; "]).join(lines)
    return text, edges, order, {x: labels[x] if x in seen else x for x in order}, words, down


def check(text, edges, order, labels, words, down, twice=0, seats=None):
    """What's wrong with it: [(kind, details)]"""
    glyphs, total = draw(text)
    glyphs, titles, colours = subgraphs(glyphs)
    wrong, boxes = [], {}
    # Each box is followed by its text
    for i, (g, x, y) in enumerate(glyphs):
        if g.startswith("box."):
            said = ""
            for h, _, _ in glyphs[i + 1:]:
                if h.startswith("L"):
                    spaced, letter = h.startswith("L_"), h.split(".", 1)[1]
                    said += (" " if letter[2:].isdigit() else letters[letter].strip()) + (" " if spaced else "")  # the space itself is an empty glyph
                elif h == "bk":
                    break
            _, shape, size = g.split(".")
            half = M.PEAK if shape in M.SHORTER or shape in "DC" else M.TALL
            boxes.setdefault(" ".join(said.split()), []).append((x, y - M.MIDDLE, M.BOX_MIN + int(size) * M.BOX_STEP, half, M.SLOPE if shape in ("D", "C", M.TALLER["D"]) else half))
    if sorted(boxes) != sorted(set(labels.values())) and len(set(labels.values())) == len(labels):
        return [("boxes", f"{sorted(boxes)} instead of {sorted(labels.values())}")]
    counts = Counter(labels.values())
    if any(counts[t] > 1 for t in counts):
        return []  # two boxes with the same text, so we can't tell which is which
    widths = {x: boxes[labels[x]][0][2] for x in order}
    half, side = ({x: boxes[labels[x]][0][i] for x in order} for i in (3, 4))  # how tall it is, from the middle, and a little to the right of that
    off = lambda a, b, most: abs(a - b) > most + abs(b) / 5000  # noqa: many small steps, each one rounded
    lines_in = [lines_of(x, down) if x else [0] for x in words]
    long = [max(x) for x in lines_in]
    placed, column, last, deepest = layout(edges, order, widths, down, long, seats)
    room = lambda x, classes: next((i for i, w in enumerate(classes) if i and w >= x + 500), len(classes) - 1)  # noqa
    size = max((room(x, M.LABEL) for x in long if x), default=0)
    # The lanes, as the font chose them
    ranks = {x: placed[x][0] for x in order}
    runs, new = [], True
    for g, x, y in glyphs:
        if g == "bk":
            new = True
        elif new and g.split(".")[0] in ("run", "runA", "runB", "far"):
            runs.append((x, y - M.MIDDLE + exits[g][1]))
            new = False
    passing = [i for i, (a, b) in enumerate(edges) if ranks[b] - ranks[a] > 1]
    if len(runs) != len(passing):
        return [("lanes", f"{len(runs)} instead of {len(passing)}")]
    lanes = {i: run[0] if down else run[1] for i, run in zip(passing, runs)}
    spot = spots(edges, ranks, long, lanes)
    late = "start" in spot.values()  # then there's more room between the ranks
    row = M.ROW[2 if late else 1 if size else 0]
    # Left to right, each rank has its own width, and so has each gap
    wide = [next((w for w in M.WIDE if w >= max(widths[x] for x in order if ranks[x] == r)), M.WIDE[-1]) for r in range(deepest + 1)]
    tails, leads = [0] * (deepest + 1), [0] * (deepest + 1)
    for i, at in spot.items():
        a, b = (ranks[x] for x in edges[i])
        about = math.ceil(long[i] / M.BOX_STEP) * M.BOX_STEP - M.BOX_STEP / 2 if len(lines_in[i]) > 1 else long[i]  # what it knows about the widest line
        for kind, some, r in (("above", tails, b - 1), ("lane", tails, a), ("beside", tails, a - 1), ("start", leads, a)):
            if at == kind:
                some[r] = max(some[r], room(about, M.ROOM))
    left = [0]
    for w, t, l in zip(wide, tails, leads):
        left.append(left[-1] + w + M.LEAD[l] + M.SWING + M.TAIL[t])
    where = {}
    for x in order:
        rank, place = placed[x]
        found = boxes[labels[x]]
        if len(found) > 1:
            wrong.append(("drawn twice", x))
        if down:
            want = (M.COLUMN[column] + M.GAP) * (place + 1) / 2, -row * rank
        else:
            want = left[rank] + widths[x] / 2, -M.LANE * place
        where[x] = *want, widths[x]
        if off(found[0][0], want[0], 8) or off(found[0][1], want[1], 8):
            wrong.append(("place", f"{x} at {found[0][:2]} instead of {want}"))
    # Labels on arrows, in the order they're written
    found, said = [], [i for i in range(len(edges)) if long[i]]
    start = end = None
    for g, x, y in glyphs:
        if g.startswith("E"):
            start = start or (x, y)
        elif start and g == "bk":
            found.append(start)
            start = None
    if len(found) != len(said):
        return [*wrong, ("labels", f"{len(found)} instead of {len(said)}")]
    for i, (x, y) in zip(said, found):
        (a, b), width = edges[i], long[i]
        (ax, ay, _), (bx, by, _) = where[a], where[b]
        up_from, up_to = ({edges[j][end] for j in range(len(edges)) if ranks[edges[j][1]] < ranks[edges[j][0]]} for end in (0, 1))
        middle = lambda node, busy: min(0, M.SIDE - M.BESIDE - width / 2) if node in busy else 0  # noqa: to the left of an arrow going up
        first, above = lines_in[i][0], (len(lines_in[i]) - 1) * M.LEADING / 2  # we know where the first line is
        if down:
            want = {"above": lambda: (bx + middle(b, up_from), by + M.ROW[1] - M.PEAK - M.BEND - M.HOLE), "start": lambda: (ax + middle(a, up_to), ay - M.PEAK - M.HOLE),
                    "lane": lambda: (lanes[i], ay - M.PEAK - M.BEND - M.HOLE * (3 if late else 1)),
                    "beside": lambda: (ax + M.SIDE + M.BESIDE + width / 2, ay + (M.TALL + M.ROW[1] - M.PEAK - M.BEND - 2 * M.HOLE) / 2),
                    "under": lambda: (ax, ay - M.PEAK - 900)}[spot[i]]()
        else:
            ra, rb, tail = ranks[a], ranks[b], lambda r: M.TAIL[tails[r]]  # noqa
            want = {"above": lambda: (left[rb] - (tail(rb - 1) + M.HEAD) / 2, by + above), "start": lambda: (left[ra] + wide[ra] + M.LEAD[leads[ra]] / 2, ay + above),
                    "lane": lambda: (left[ra + 1] - tail(ra) / 2, lanes[i] + M.OVER + 2 * above), "beside": lambda: (left[ra] - tail(ra - 1) / 2, ay - 1500),
                    "under": lambda: (left[ra], ay - 2300)}[spot[i]]()
        if off(x + first / 2, want[0], 40) or off(y, want[1], 12):
            wrong.append(("label", f"{words[i]} of {a} to {b} ({spot[i]}) at {x + first / 2:.0f} {y:.0f} instead of {want}"))
    # Arrows, in the order they're written
    ends, lines = [], []
    for g, x, y in glyphs:
        y -= M.MIDDLE
        kind = g.split(".")[0]
        if kind in anchors_of:
            dx, dy = exits[g]
            if anchors_of[kind]:
                ends.append((x + dx, y + dy, kind))
            else:
                lines.append((x, y, x + dx, y + dy))
    twos = sum(g.split(".")[0] in ("stub2", "stub02", "line2", "lstub2") or g.startswith("ustub.") and g.endswith("2") and len(g.rsplit(".", 1)[1]) == 2 for g, _, _ in glyphs)
    if twos != twice:
        wrong.append(("two heads", f"{twos} instead of {twice}"))
    if len(ends) != len(edges):
        return [*wrong, ("arrows", f"{len(ends)} instead of {len(edges)}")]
    for (a, b), (x, y, kind) in zip(edges, ends):
        bx, by, w = where[b]
        want = {"tip": (bx, by + half[b]), "utip": (bx, by - side[b]), "nib": (bx - w / 2, by),
                "lnib": (bx + w / 2, by), "duck": (bx, by - M.PEAK), "loop": (x, y)}[kind]
        if kind == "lnib":
            x, y = bx + w / 2, y  # it's drawn from the edge of the column
        if off(x, want[0], 12) or off(y, want[1], 12):
            wrong.append(("arrow", f"{a} to {b} ends at {x:.0f} {y:.0f} instead of {want}"))
    for x0, y0, x1, y1 in lines:
        for n, (bx, by, w) in where.items():
            inside = 40
            if min(x0, x1) < bx + w / 2 - inside and max(x0, x1) > bx - w / 2 + inside and min(y0, y1) < by + side[n] - inside and max(y0, y1) > by - side[n] + inside:
                wrong.append(("crossing", n))
    pitch = M.COLUMN[column] + M.GAP
    beside = max(0, M.LABEL[size] - pitch / 2) if "beside" in spot.values() else 0  # room for the label of an arrow going up
    want = (pitch * (last + 2) / 2 + M.SIDE + beside) if down else left[deepest] + wide[deepest]
    if off(total, want, 20):
        wrong.append(("width", f"{total:.0f} instead of {want:.0f}"))
    return wrong


measure = M.VM("x", base="sans", chars=M.every_letter())
each = {}


def width_of(word):
    """How wide the font thinks a word in a label on an arrow is."""
    for ch in word:
        each[ch] = each.get(ch) or max(1, round(measure.w(measure.g(ch)) * .88 / M.UNIT))
    return sum(each[ch] for ch in word)


def lines_of(label, down):
    """The width of each line of a label on an arrow. Only those from left to right have more than one."""
    gap, stops, end = max(1, round(measure.space / M.UNIT)), [], 0
    for word in re.split(r"([ \n])", label.replace("\n", " ") if down else label):
        if word in (" ", "\n"):
            stops += [(end + gap, True)] + [(end + gap, False)] * (word == "\n")
            end += gap
        else:
            end += width_of(word)
    if down:
        return [end * M.UNIT]
    stops.append((end, True))
    lines, start = [], 0
    for (at, soft), (following, _) in zip(stops, stops[1:]):
        if len(lines) < 2 and not (soft and following // M.FINE <= start // M.FINE + M.WRAP_ARROW):
            lines.append((at - start - (gap if soft else 0)) * M.UNIT)
            start = at
    return [*lines, (end - start) * M.UNIT]


def main():
    many, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 500, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rng = random.Random(seed)
    checked, skipped, bad, kinds, shown = 0, 0, 0, Counter(), 0
    for _ in range(many):
        sample = diagram(rng)
        try:
            wrong = check(*sample)
        except TooBig:
            skipped += 1
            continue
        checked += 1
        serious = [w for w in wrong if w[0] != "crossing"]
        kinds.update({w[0] for w in wrong})
        if serious:
            bad += 1
            if shown < 6:
                shown += 1
                print(sample[0], "\n   ", serious[:4])
    print(f"{checked} checked, {skipped} too big, {bad} wrong. {dict(kinds)}")


def setup():
    """What the font's own tables say: its letters, and where the piece after each piece of an arrow starts."""
    global letters, exits, anchors_of
    from fontTools.ttLib import TTFont
    table = TTFont(FONT)
    letters = {v: chr(k) for k, v in table.getBestCmap().items() if k != 0xA0}
    letters |= {f"br{i}": " " for i in range(len(M.BREAKS))} | {f"tag{i}": "" for i in range(len(M.TAGS))} | {f"code{i}": ch for i, ch in enumerate(M.CODES.values())}
    chains = [getattr(x, "ExtSubTable", x) for x in table["GPOS"].table.LookupList.Lookup[0].SubTable]
    exits = {g: (r.ExitAnchor.XCoordinate * SCALE, r.ExitAnchor.YCoordinate * SCALE) for chain in chains for g, r in zip(chain.Coverage.glyphs, chain.EntryExitRecord) if r.ExitAnchor}
    anchors_of = {**dict.fromkeys("tip utip nib lnib duck loop".split(), True), **dict.fromkeys("run runA runB urun urunB urunA far lfar".split(), False)}


setup()
if __name__ == "__main__":
    main()
