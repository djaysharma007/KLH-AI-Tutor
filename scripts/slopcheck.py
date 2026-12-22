#!/usr/bin/env python3
"""Check UI code, prompts, README, and deck JSON for banned AI-slop patterns."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent

BANNED_WORDS = [
    "delve",
    "tapestry",
    "testament",
    "pivotal",
    "crucial",
    "intricate",
    "landscape",
    "foster",
    "underscore",
    "enhance",
    "seamless",
    "unlock",
    "empower",
    "elevate",
    "leverage",
    "robust",
    "journey",
]

BANNED_WORD_RE = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in BANNED_WORDS) + r")\b",
    re.IGNORECASE,
)

EM_DASH = "\u2014"

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "]+"
)

CSS_BANNED_RE = re.compile(
    r"(linear-gradient|radial-gradient|conic-gradient|backdrop-filter)",
    re.IGNORECASE,
)

HEX_COLOR_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

ALLOWED_HEX = {
    "#EDE6E3",  # parchment
    "#DADAD9",  # alabaster
    "#36382E",  # charcoal
    "#F06449",  # tomato
    "#5BC3EB",  # aqua
    "#800000",  # deck maroon
    "#1F2A5C",  # deck navy
}

EXEMPT_JSON_KEYS = {"sources", "quote", "excerpt", "source_text", "chunk_text"}
TEXT_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".css", ".html", ".md", ".txt", ".json"}
IGNORE_MARKER = "slopcheck:ignore"


def iter_default_targets() -> list[Path]:
    targets: list[Path] = []
    web_src = ROOT / "web" / "src"
    if web_src.exists():
        targets.extend(sorted(p for p in web_src.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES))
    prompts_dir = ROOT / "prompts"
    if prompts_dir.exists():
        targets.extend(sorted(p for p in prompts_dir.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES))
    readme = ROOT / "README.md"
    if readme.exists():
        targets.append(readme)
    media_dir = ROOT / "media"
    if media_dir.exists():
        targets.extend(sorted(p for p in media_dir.rglob("*.deck.json") if p.is_file()))
    return targets


def check_text_lines(path: Path, lines: Iterable[str], is_prompt: bool, is_code_or_css: bool) -> list[str]:
    issues: list[str] = []
    rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    for idx, line in enumerate(lines, start=1):
        if IGNORE_MARKER in line:
            continue
        if EM_DASH in line:
            issues.append(f"{rel}:{idx}: em dash found")
        if EMOJI_RE.search(line):
            issues.append(f"{rel}:{idx}: emoji found")
        # Prompts intentionally list banned words when instructing the LLM.
        if not is_prompt:
            m = BANNED_WORD_RE.search(line)
            if m:
                issues.append(f"{rel}:{idx}: banned word '{m.group(0)}'")
        if is_code_or_css:
            cm = CSS_BANNED_RE.search(line)
            if cm:
                issues.append(f"{rel}:{idx}: banned CSS '{cm.group(0)}'")
            for hm in HEX_COLOR_RE.finditer(line):
                hex_val = hm.group(0).upper()
                if hex_val not in ALLOWED_HEX:
                    issues.append(f"{rel}:{idx}: disallowed hex colour {hex_val}")
    return issues


def check_json_value(path: Path, obj: object, key_path: str = "$") -> list[str]:
    issues: list[str] = []
    rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in EXEMPT_JSON_KEYS:
                continue
            issues.extend(check_json_value(path, v, f"{key_path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            issues.extend(check_json_value(path, item, f"{key_path}[{i}]"))
    elif isinstance(obj, str):
        if EM_DASH in obj:
            issues.append(f"{rel}:{key_path}: em dash found")
        if EMOJI_RE.search(obj):
            issues.append(f"{rel}:{key_path}: emoji found")
        m = BANNED_WORD_RE.search(obj)
        if m:
            issues.append(f"{rel}:{key_path}: banned word '{m.group(0)}'")
        for hm in HEX_COLOR_RE.finditer(obj):
            hex_val = hm.group(0).upper()
            if hex_val not in ALLOWED_HEX:
                issues.append(f"{rel}:{key_path}: disallowed hex colour {hex_val}")
    return issues


def check_file(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        return [f"{path}: failed to read ({exc})"]

    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
            return check_json_value(path, data)
        except json.JSONDecodeError as exc:
            return [f"{path}: invalid JSON ({exc})"]

    rel_parts = set(path.relative_to(ROOT).parts) if path.is_relative_to(ROOT) else set(path.parts)
    is_prompt = "prompts" in rel_parts
    is_code_or_css = path.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".css", ".html"}
    return check_text_lines(path, text.splitlines(), is_prompt=is_prompt, is_code_or_css=is_code_or_css)


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        targets = [Path(a).resolve() for a in argv[1:]]
    else:
        targets = iter_default_targets()

    if not targets:
        print("slopcheck: no targets found yet (ok)")
        return 0

    all_issues: list[str] = []
    for target in targets:
        if target.is_file():
            all_issues.extend(check_file(target))
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file() and child.suffix.lower() in TEXT_SUFFIXES:
                    all_issues.extend(check_file(child))

    if all_issues:
        print("slopcheck: FAILED")
        for issue in all_issues:
            print(f"  - {issue}")
        return 1

    print(f"slopcheck: PASSED ({len(targets)} files checked)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
