import re
from pathlib import Path

src_dir = Path("frontend/src")
all_jsx = list(src_dir.rglob("*.jsx")) + list(src_dir.rglob("*.js"))

listeners_without_cleanup = []
intervals_without_cleanup = []
forms_without_prevent_default = []
dangerously_set_html = []
empty_catch_blocks = []
inline_styles_large = []

for f in all_jsx:
    if ".test." in f.name:
        continue
    content = f.read_text(encoding="utf-8")
    rel_path = f.relative_to(src_dir)

    # 1. Check addEventListener without removeEventListener
    add_count = len(re.findall(r"addEventListener\s*\(", content))
    remove_count = len(re.findall(r"removeEventListener\s*\(", content))
    if add_count > remove_count:
        listeners_without_cleanup.append((rel_path, add_count, remove_count))

    # 2. Check setInterval without clearInterval
    set_int = len(re.findall(r"setInterval\s*\(", content))
    clr_int = len(re.findall(r"clearInterval\s*\(", content))
    if set_int > clr_int:
        intervals_without_cleanup.append((rel_path, set_int, clr_int))

    # 3. Check dangerouslySetInnerHTML (XSS vulnerability check)
    if "dangerouslySetInnerHTML" in content:
        dangerously_set_html.append(rel_path)

    # 4. Check empty catch blocks: catch (e) {} or catch {}
    empty_catches = re.findall(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}", content)
    if empty_catches:
        empty_catch_blocks.append((rel_path, len(empty_catches)))

    # 5. Form onSubmit without preventDefault
    form_matches = re.finditer(r"<form[^>]*onSubmit=\{([^}]+)\}", content)
    for m in form_matches:
        fn_name = m.group(1).strip()
        # check if e.preventDefault() is in the component
        if "preventDefault" not in content:
            forms_without_prevent_default.append((rel_path, fn_name))

print(f"1. Event Listeners without removeEventListener: {len(listeners_without_cleanup)}")
for p, a, r in listeners_without_cleanup:
    print(f"   {p}: {a} added, {r} removed")

print(f"\n2. setInterval without clearInterval: {len(intervals_without_cleanup)}")
for p, s, c in intervals_without_cleanup:
    print(f"   {p}: {s} set, {c} cleared")

print(f"\n3. dangerouslySetInnerHTML usages (XSS check): {len(dangerously_set_html)}")
for p in dangerously_set_html:
    print(f"   {p}")

print(f"\n4. Silent Empty Catch Blocks: {len(empty_catch_blocks)}")
for p, count in empty_catch_blocks:
    print(f"   {p}: {count} empty catch blocks")

print(f"\n5. Forms without preventDefault: {len(forms_without_prevent_default)}")
for p, fn in forms_without_prevent_default:
    print(f"   {p}: {fn}")
