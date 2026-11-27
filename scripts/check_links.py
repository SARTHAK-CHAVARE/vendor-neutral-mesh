#!/usr/bin/env python3
"""Check relative links and #anchors in the project's Markdown files.

    python3 scripts/check_links.py [file.md ...]     default: every *.md in the repo

External (http/https/mailto) links are not fetched. Anchors are computed the way
GitHub renders headings (lower case, punctuation removed, spaces to hyphens,
-1/-2 suffixes for duplicates). Exits 1 if any link is broken.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", ".tools", ".build", "node_modules", "results", ".git"}
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
INLINE_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def visible_lines(text: str):
    """Yield (line_number, line) outside fenced code blocks."""
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield number, line


def slugify(heading: str) -> str:
    text = INLINE_LINK.sub(r"\1", heading).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)  # \w keeps Unicode letters, digits and "_"
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    result = set()
    for _, line in visible_lines(path.read_text(encoding="utf-8")):
        match = HEADING.match(line)
        if not match:
            continue
        slug = slugify(match.group(2))
        if slug in seen:
            seen[slug] += 1
            slug = f"{slug}-{seen[slug]}"
        else:
            seen[slug] = 0
        result.add(slug)
    return result


def check_file(path: Path) -> list[str]:
    problems = []
    for number, line in visible_lines(path.read_text(encoding="utf-8")):
        for target in LINK.findall(line):
            if re.match(r"^(https?:|mailto:)", target):
                continue
            file_part, _, anchor = target.partition("#")
            dest = (path.parent / file_part).resolve() if file_part else path
            where = f"{path.relative_to(REPO_ROOT)}:{number}"
            if not dest.exists():
                problems.append(f"{where}: missing file '{file_part}'")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                problems.append(f"{where}: no heading for '#{anchor}' in {dest.relative_to(REPO_ROOT)}")
    return problems


def markdown_files() -> list[Path]:
    return sorted(
        p
        for p in REPO_ROOT.rglob("*.md")
        if not any(part in SKIP_DIRS or part.startswith(".") for part in p.relative_to(REPO_ROOT).parts)
    )


def main(argv: list[str]) -> int:
    files = [Path(a).resolve() for a in argv] or markdown_files()
    problems = [p for f in files for p in check_file(f)]
    for problem in problems:
        print(problem)
    print(f"Checked {len(files)} Markdown files: {len(problems)} broken link(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
