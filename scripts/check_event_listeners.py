import re
from pathlib import Path

src_dir = Path("frontend/src")
all_files = list(src_dir.rglob("*.jsx")) + list(src_dir.rglob("*.js"))

for f in all_files:
    if ".test." in f.name:
        continue
    content = f.read_text(encoding="utf-8")
    lines = content.split("\n")
    for i, l in enumerate(lines, 1):
        if "addEventListener" in l:
            # check the surrounding 30 lines for removeEventListener
            start = max(0, i - 15)
            end = min(len(lines), i + 25)
            block = "\n".join(lines[start:end])
            if "removeEventListener" not in block:
                print(f"MISSING REMOVAL: {f.relative_to(src_dir)}:{i} -> {l.strip()}")
