"""Do style, classDef, class and ::: give each box the colour they say? Random flowcharts, with subgraphs and without.

    python tests/colour_test.py [how many] [seed]
"""

import random
import sys

import fuzz
import mermaid as M

rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
FILLS = {"#e3f2fd": 1, "#3b82f6": 1, "#FFF3E0": 2, "orange": 2, "#e8f5e9": 3, "#afa": 3, "#f3e5f5": 4, "#ede9fe": 4, "#fbcfe8": 5, "#f9f": 5, "#0ea5b7": 6, "#ff0": 7, "#fef3c7": 7,
         "#ffebee": 8, "#f00": 8, "#ffffff": 0, "#eee": 0, "none": 0}
NODES = "A B C D E F db kv2 api Worker hot web-app".split()
CLASSES = "hot cold storage ext db default-ish c1 A important".split()


def diagram():
    nodes = rng.sample(NODES, rng.randint(2, 8))
    classes = rng.sample(CLASSES, rng.randint(0, 5))
    fill = {name: rng.choice([*FILLS]) for name in classes}
    want, first, lines = {}, {}, []

    def say(x):
        if x not in first:
            first[x] = f"{x}{rng.choice(['', '[Some words]', '(ab)', '{Is it?}'])}"
            if classes and rng.random() < .3:
                cls = rng.choice(classes)
                want[x] = FILLS[fill[cls]]
                return f"{first[x]}:::{cls}"
            return first[x]
        return x

    for a, b in zip(nodes, nodes[1:]):
        lines.append(f"{say(a)} --> {say(b)}")
    if rng.random() < .4:  # one subgraph, that has the first few in it
        inside = nodes[:rng.randint(2, len(nodes))]
        lines = ["subgraph S1[A title]", *lines[:len(inside) - 1], "end", *lines[len(inside) - 1:]]
    else:
        inside = []
    end = [f"classDef {x} {rng.choice(['', 'stroke:#333,'])}fill:{fill[x]}{rng.choice(['', ',color:#123456', ',stroke-width:4px;'])}" for x in classes]
    left = [x for x in nodes if x not in want]
    rng.shuffle(left)
    while left and rng.random() < .6:
        some, left = left[:rng.randint(1, 3)], left[3:]
        if classes and rng.random() < .5:
            cls = rng.choice(classes)
            end.append(f"class {','.join(some)} {cls}")
        else:
            cls = None
            colour = rng.choice([*FILLS])
            some = some[:1]
            end.append(f"style {some[0]} fill:{colour}")
        want |= {x: FILLS[fill[cls] if cls else colour] for x in some}
    if rng.random() < .3:
        end.append(f"style {rng.choice(nodes)} stroke:#f00,stroke-width:2px")  # not a fill
    if rng.random() < .3:
        end.append("linkStyle 0 stroke:#f00")
    rng.shuffle(end)
    if classes and rng.random() < .3:  # classes come first
        defs = [x for x in end if x.startswith("classDef")]
        lines, end = [*defs, *lines], [x for x in end if x not in defs]
    text = rng.choice(["flowchart TD", "graph LR"]) + rng.choice([" ", "; "]) + " ".join([*lines, *end])
    return text, nodes, {x: want.get(x, 1 if x in inside else 0) for x in nodes}


def colours(text):
    """In the order of the boxes in the text, which is that of the names."""
    return [int(more[0][1:]) if (more := g.split(".")[3:]) else 0 for g, _, _ in fuzz.draw(text)[0] if g.startswith("box.")]


many, wrong = int(sys.argv[1]) if len(sys.argv) > 1 else 1500, 0
for _ in range(many):
    text, nodes, want = diagram()
    found = colours(text)
    if found != [want[x] for x in nodes]:
        wrong += 1
        if wrong < 8:
            print("WRONG", text, "\n   ", found, "instead of", [want[x] for x in nodes])
print(f"{many} flowcharts with colours, {wrong} wrong")
sys.exit(bool(wrong))
