#!/usr/bin/env python3
"""Validate the checkout-local HACS repository contract.

Contract version 1 deliberately covers only files available in this checkout.
It does not claim GitHub visibility, default-branch correctness, release or
asset availability, ref resolution, or successful registration in HACS.
Those are remote service behaviours and are outside this token-free check.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

CONTRACT_VERSION = 1
ALLOWED_HACS_KEYS: dict[str, type] = {
    "content_in_root": bool,
    "filename": str,
    "hide_default_branch": bool,
    "homeassistant": str,
    "name": str,
    "render_readme": bool,
    "zip_release": bool,
}
SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
EXACT_REQUIREMENT = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9._,-]+\])?==[^<>=!~\s]+$"
)


def _read_json(path: Path, errors: list[str]) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"missing required file: {path}")
    except json.JSONDecodeError as err:
        errors.append(f"invalid JSON in {path}: {err}")
    return None


def _https_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlsplit(value)
    return parsed.scheme == "https" and bool(parsed.netloc)


def validate_repository(root: Path) -> list[str]:
    """Return deterministic contract violations for a repository checkout."""
    root = root.resolve()
    errors: list[str] = []

    hacs = _read_json(root / "hacs.json", errors)
    if isinstance(hacs, dict):
        unknown = sorted(set(hacs) - set(ALLOWED_HACS_KEYS))
        if unknown:
            errors.append(f"hacs.json has unsupported contract-v{CONTRACT_VERSION} keys: {unknown}")
        for key, value in hacs.items():
            expected = ALLOWED_HACS_KEYS.get(key)
            if expected is not None and type(value) is not expected:
                errors.append(f"hacs.json key {key!r} must be {expected.__name__}")
        if not isinstance(hacs.get("name"), str) or not hacs["name"].strip():
            errors.append("hacs.json name must be a nonempty string")
        if hacs.get("content_in_root") is True:
            errors.append("content_in_root=true is incompatible with this integration layout")
        if hacs.get("zip_release") is True:
            filename = hacs.get("filename")
            if not isinstance(filename, str) or not filename.endswith(".zip"):
                errors.append("zip_release=true requires a .zip filename")
    elif hacs is not None:
        errors.append("hacs.json must contain a JSON object")

    integrations_root = root / "custom_components"
    integration_dirs = sorted(
        path.parent for path in integrations_root.glob("*/manifest.json") if path.is_file()
    )
    if len(integration_dirs) != 1:
        errors.append(f"expected exactly one integration directory, found {len(integration_dirs)}")
    else:
        integration = integration_dirs[0]
        for filename in ("__init__.py", "manifest.json", "strings.json"):
            if not (integration / filename).is_file():
                errors.append(f"missing required integration file: {integration.name}/{filename}")

        manifest = _read_json(integration / "manifest.json", errors)
        if isinstance(manifest, dict):
            if manifest.get("domain") != integration.name:
                errors.append("manifest domain must match the integration folder name")
            version = manifest.get("version")
            if not isinstance(version, str) or SEMVER.fullmatch(version) is None:
                errors.append("manifest version must be valid SemVer")
            codeowners = manifest.get("codeowners")
            if not isinstance(codeowners, list) or not codeowners or any(
                not isinstance(owner, str) or not owner.startswith("@") for owner in codeowners
            ):
                errors.append("manifest codeowners must be a nonempty list of @handles")
            for key in ("documentation", "issue_tracker"):
                if not _https_url(manifest.get(key)):
                    errors.append(f"manifest {key} must be a nonempty HTTPS URL")
            requirements = manifest.get("requirements")
            if not isinstance(requirements, list) or any(
                not isinstance(requirement, str)
                or EXACT_REQUIREMENT.fullmatch(requirement) is None
                for requirement in requirements
            ):
                errors.append("manifest requirements must be a list of exact == pins")
            config_flow = manifest.get("config_flow")
            config_flow_file = (integration / "config_flow.py").is_file()
            if type(config_flow) is not bool:
                errors.append("manifest config_flow must be a boolean")
            elif config_flow != config_flow_file:
                errors.append("manifest config_flow must match config_flow.py presence")
        elif manifest is not None:
            errors.append("manifest.json must contain a JSON object")

    for filename in ("README.md", "LICENSE"):
        path = root / filename
        if not path.is_file() or not path.read_text(encoding="utf-8").strip():
            errors.append(f"{filename} must exist and be nonempty")

    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    errors = validate_repository(root)
    if errors:
        print(f"HACS local contract v{CONTRACT_VERSION} failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"HACS local contract v{CONTRACT_VERSION} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
