#!/usr/bin/env python3
"""Fail if the public repository contains private data, binaries, or local paths."""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

ALLOWED_SUFFIXES = {
    ".yml", ".yaml", ".toml", ".json", ".py", ".sh", ".md", ".txt",
    ".h", ".c", ".cpp", ".dts", ".dtsi", ".gitignore", "",
}
ALLOWED_NAMES = {"salami_macos_defconfig", ".gitignore"}
FORBIDDEN_SUFFIXES = {
    ".img", ".bin", ".mbn", ".fw", ".elf", ".ipsw", ".dmg", ".aea",
    ".dbr", ".fd", ".efi", ".key", ".pem", ".p12", ".dtb", ".dtbo",
}
FORBIDDEN_PATTERNS = [
    (re.compile(r"(?i)D:\\\\?OnePlus11-macOS"), "local Windows workspace path"),
    (re.compile(r"(?i)C:\\\\?Users\\\\"), "local Windows user path"),
    (re.compile(r"BEGIN [A-Z0-9 ]*PRIVATE KEY"), "private key block"),
    (re.compile(r"(?i)inventory-PHB110"), "device inventory reference"),
    (re.compile(r"(?i)phb110-gpu\.json"), "private GPU manifest reference"),
    (re.compile(r"(?i)salami-gpu"), "private GPU firmware path"),
    (re.compile(r"(?i)PHB110_16\.0\."), "specific unit build string"),
    (re.compile(r"(?i)\b(imei|serialno|ro\.serialno)\s*[:=]\s*['\"]?[A-Za-z0-9]{8,}"), "possible device serial/IMEI"),
]
MAX_FILE_BYTES = 512 * 1024


def main() -> int:
    errors: list[str] = []
    checked = 0
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if ".git" in rel.parts or path.is_dir():
            continue
        checked += 1
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            errors.append(f"{rel}: forbidden binary extension '{path.suffix}'")
            continue
        if path.suffix.lower() not in ALLOWED_SUFFIXES and path.name not in ALLOWED_NAMES:
            errors.append(f"{rel}: unexpected extension '{path.suffix}'")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"{rel}: file too large ({size} bytes > {MAX_FILE_BYTES})")
        if path.name == "check-sanitized.py":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"{rel}: non-UTF-8 file")
            continue
        for regex, label in FORBIDDEN_PATTERNS:
            if regex.search(text):
                errors.append(f"{rel}: matched {label}")

    if errors:
        print("PRIVACY/SAFETY CHECK FAILED:", file=sys.stderr)
        for item in errors:
            print("  -", item, file=sys.stderr)
        return 1
    print(f"PASS: {checked} files checked; no private paths, keys, device IDs, or binary blobs found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
