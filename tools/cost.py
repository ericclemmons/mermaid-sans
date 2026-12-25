"""How much of Chrome's work limit does a text use, and which passes use it?

    python tools/cost.py fonts/MermaidSans.ttf "graph TD; A --> B" [how many passes to list]

Over 100% the shaper quietly skips the rest of the program. Run tools/build_meter.sh first.
"""

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def meter(font, texts, *flags):
    return subprocess.run([HERE / "meter", str(font), *flags], input="\n".join(texts) + "\n", capture_output=True, text=True, check=True).stdout


def passes(font):
    """What the passes of a font are called, by number. fontvm writes this down when it saves one."""
    found = HERE.parent / "build" / f"{Path(font).stem}.json"
    return json.loads(found.read_text()) if found.exists() else {}


if __name__ == "__main__":
    font, text, many = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 20
    first, *rest = meter(font, [text], "-v").splitlines()
    names, groups = passes(font), Counter()
    rows = [tuple(map(int, re.findall(r"\d+", line)[:2])) for line in rest if line.startswith("  ")]
    print(first)
    for number, spent in rows[:many]:
        print(f"{spent:8}  {names.get(str(number), number)}")
    for number, spent in rows:
        groups[re.sub(r"\d+(\.\d+)?", "#", names.get(str(number), str(number)))] += spent
    print("in groups:", ", ".join(f"{name} {spent}" for name, spent in groups.most_common(many)))
