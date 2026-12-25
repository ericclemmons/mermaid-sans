"""The layout the Mermaid font should come up with, written the ordinary way."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import mermaid as M


class TooBig(Exception):
    pass


def layout(edges, order, widths=None, top_down=True, labels=(), seats=None):
    """edges: [(from, to)] in the order they're written. order: the nodes, as they're first mentioned. widths: of
    their boxes, in thousandths. labels: how wide the label on each arrow is, or 0. seats: the order they sit in, if
    that's not the same as the one they're mentioned in. Gives {node: (rank, place)}, the
    class of the columns, the last place that's used, and the last rank."""
    if len(order) > M.NODES:
        raise TooBig("nodes")
    number = {x: i for i, x in enumerate(order)}
    arrows = [(number[a], number[b]) for a, b in edges]
    n = len(order)
    rank = [0] * n

    def push(k, counts):
        for i, (a, b) in enumerate(arrows):
            if a == k and b != k and counts(i, a, b) and rank[b] <= rank[k]:
                if rank[k] + 1 >= M.RANKS:
                    raise TooBig("ranks")
                rank[b] = rank[k] + 1

    for k in range(n):
        push(k, lambda i, a, b: b > a)
    pointing_back = [i for i, (a, b) in enumerate(arrows) if b < a and rank[b] <= rank[a]]
    late = set()
    for number, i in enumerate(pointing_back[:len(M.SWEEPS)]):
        a, b = arrows[i]
        reached = {b}
        for go in range(M.SWEEPS[number]):
            if go:
                reached |= {y for j, (x, y) in enumerate(arrows) if x in reached and y < x and (j in late or j not in pointing_back)}
            for k in range(n):
                if k in reached:
                    reached |= {y for x, y in arrows if x == k and y > k}
        if a not in reached:
            late.add(i)
    if late:
        for _ in range(2):
            for k in range(n):
                push(k, lambda i, a, b: i in late or i not in pointing_back)

    seated = [order.index(x) for x in seats or order]
    ranks = [[k for k in seated if rank[k] == r] for r in range(M.RANKS)]
    if max(map(len, ranks)) > M.ACROSS:
        raise TooBig("across")
    place = {}
    for r, nodes in enumerate(ranks):
        middle = 0
        if r:
            sources = [max(-M.SHIFT, min(M.SHIFT, place[a])) for a, b in arrows if rank[b] == r and a in place]
            if sources:
                middle = int((sources[0] + sources[-1]) / 2)
        for i, k in enumerate(nodes):
            place[k] = middle + 2 * i - (len(nodes) - 1)
        # nodes of this rank only count as placed once the rank is done, which they are now

    # Top-down, the columns have to be as wide as the boxes that have others next to them, with room for the labels on
    # the arrows. If there are neither, the widest box counts.
    widths = {k: (widths or {}).get(order[k], M.BOX_MIN) for k in range(n)}
    needs = [widths[k] for k in range(n) if not top_down or len(ranks[rank[k]]) > 1]
    if top_down:
        for (a, b), width in zip(arrows, labels):
            down = rank[b] - rank[a]
            if width and down < 0:  # the label is to the right of the arrow
                needs.append(M.SIDE + M.BESIDE + width + 250 - M.GAP)
            elif width:  # if the arrow passes other ranks it can be halfway between two columns
                needs.append((2 * width if down > 1 else width) + M.LABEL_GAP - M.GAP)
    needs = max(needs or widths.values())
    column = min([i for i, w in enumerate(M.COLUMN) if needs <= w] or [len(M.COLUMN) - 1])
    extra = lambda k: max(0, -int(-(widths[k] + M.GAP) // (M.COLUMN[column] + M.GAP)) - 1) if top_down else 0  # noqa
    left = min(place[k] - extra(k) for k in range(n))
    left = min(left, 0)
    placed = {order[k]: (rank[k], place[k] - left) for k in range(n)}
    return placed, column, max(place[k] - left + extra(k) for k in range(n)), max(rank)


def spots(edges, rank, labels, lanes):
    """Where the label of each arrow goes: above the box it points to, at its start, in its lane, beside it if it goes
    back up, or under it if it stays in the same rank. rank: {node: rank}. lanes: {number of the arrow: which lane},
    for the ones that pass other ranks."""
    down = {i: rank[b] - rank[a] for i, (a, b) in enumerate(edges)}
    forward = [i for i in down if down[i] > 0]
    into = lambda i: [j for j in forward if edges[j][1] == edges[i][1]]  # noqa
    out_of = lambda i: [j for j in forward if edges[j][0] == edges[i][0]]  # noqa
    spot, above = {}, set()
    for i in down:
        if not labels[i] or down[i] > 1:
            continue
        if down[i] < 1:
            spot[i] = "beside" if down[i] else "under"
        elif len(into(i)) > 1 and len(out_of(i)) == 1 or edges[i][1] in above:
            spot[i] = "start"
        else:
            spot[i] = "above"
            above.add(edges[i][1])
    for i in forward:
        if labels[i] and down[i] > 1:
            passing = [j for j in out_of(i) if down[j] > 1]  # another one next to it in the same lane?
            at = passing.index(i)
            shares = any(lanes[j] == lanes[i] for j in passing[max(0, at - 1):at + 2] if j != i)
            spot[i] = "above" if shares and edges[i][1] not in above else "lane"
            if spot[i] == "above":
                above.add(edges[i][1])
    return spot
