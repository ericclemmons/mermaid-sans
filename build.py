"""Builds the font and puts it where the website finds it.

    pip install -r requirements.txt
    python build.py
"""

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXED = {"PYTHONHASHSEED": "0", "SOURCE_DATE_EPOCH": "1798070400"}  # so the same sources always give the same bytes
if any(os.environ.get(k) != v for k, v in FIXED.items()):
    os.execve(sys.executable, [sys.executable, *sys.argv], os.environ | FIXED)

sys.path.insert(0, str(ROOT / "src"))
from fontTools import subset  # noqa: E402

from mermaid import build  # noqa: E402

start = time.time()
vm = build(ROOT / "fonts" / "MermaidSans")
site = ROOT / "site"
site.mkdir(exist_ok=True)
shutil.copy(ROOT / "fonts" / "MermaidSans.woff2", site / "MermaidSans.woff2")
subset.main([str(ROOT / "src" / "base" / "Geist-Regular.ttf"), "--unicodes=U+20-7E,U+A0-FF,U+2010-2026", "--flavor=woff2", f"--output-file={site / 'Geist.woff2'}"])  # for the page itself
size = lambda kind: vm.ttf.with_suffix(kind).stat().st_size // 1000  # noqa
print(f"{len(vm.order):,} of 65,535 glyphs, {len(vm.program):,} passes, {vm.subtables:,} of 16,383 subtables, "
      f"{size('.ttf'):,} kB ttf, {size('.woff2'):,} kB woff2, {time.time() - start:.0f} s")
