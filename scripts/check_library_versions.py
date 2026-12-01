#!/usr/bin/env python3
"""Check that vendored library versions match exact manifest pins."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads(
        (root / "custom_components/gardena_smart_system_ng/manifest.json").read_text()
    )
    failed = False
    for library in ("aiogardenasmart", "aiohusqvarna"):
        version = tomllib.loads((root / library / "pyproject.toml").read_text())["project"][
            "version"
        ]
        requirements = [
            requirement
            for requirement in manifest["requirements"]
            if requirement.startswith(f"{library}==")
        ]
        manifest_version = requirements[0].split("==", maxsplit=1)[1] if requirements else ""
        print(f"{library}: pyproject={version} manifest={manifest_version or '<missing>'}")
        if version != manifest_version:
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
