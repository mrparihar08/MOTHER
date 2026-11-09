import os
import re
from pathlib import Path

src_dir = Path("frontend/src")
all_files = list(src_dir.rglob("*.js")) + list(src_dir.rglob("*.jsx"))
print(f"Scanning {len(all_files)} JavaScript/JSX files...")

hardcoded_urls = []
unsafe_target_blank = []
missing_aria_labels = []
raw_fetch_calls = []
broken_imports = []
console_logs = []

for f in all_files:
    # Skip test files for some checks
    is_test = ".test." in f.name
    with open(f, "r", encoding="utf-8") as file:
        lines = file.readlines()

    content = "".join(lines)

    # 1. Hardcoded URLs outside api.js
    if f.name not in ["api.js", "api.test.js", "App.js"]:
        matches = re.findall(r"https?://[^\s\"\'\`]+", content)
        # Filter out schemas like http://www.w3.org/2000/svg or standard cdn/fonts
        bad_urls = [u for u in matches if "w3.org" not in u and "fonts.googleapis" not in u and "schema.org" not in u and "unsplash.com" not in u]
        if bad_urls:
            hardcoded_urls.append((f.relative_to(src_dir), bad_urls))

    # 2. Raw fetch/axios calls not going through api.js
    if f.name not in ["api.js", "api.test.js", "notificationService.js"]:
        # Find fetch(...) or axios.get/post(...)
        fetches = re.findall(r"(?:fetch|axios\.(?:get|post|put|delete|patch))\s*\(", content)
        if fetches:
            raw_fetch_calls.append((f.relative_to(src_dir), len(fetches)))

    # 3. Unsafe target="_blank"
    for i, line in enumerate(lines, 1):
        if 'target="_blank"' in line or "target='_blank'" in line:
            if "rel=" not in line or "noopener" not in line:
                unsafe_target_blank.append((f.relative_to(src_dir), i, line.strip()))

    # 4. Console.log / console.error in production components
    if not is_test:
        for i, line in enumerate(lines, 1):
            if re.search(r"console\.(log|debug|warn|error)\(", line) and "eslint-disable" not in line:
                # filter out acceptable error boundary or critical logging
                if "error caught by GlobalErrorBoundary" not in line:
                    console_logs.append((f.relative_to(src_dir), i, line.strip()))

print("\n--- 1. Hardcoded URLs ---")
for f, urls in hardcoded_urls:
    print(f"{f}: {urls}")

print("\n--- 2. Raw fetch / axios calls bypassing centralized api.js ---")
for f, count in raw_fetch_calls:
    print(f"{f}: {count} calls")

print("\n--- 3. Unsafe target='_blank' (Reverse Tabnabbing Vulnerability) ---")
for f, line_no, line in unsafe_target_blank:
    print(f"{f}:{line_no} -> {line}")

print(f"\n--- 4. Console log statements count: {len(console_logs)} ---")
