"""Positive and negative fixtures for the checkout-local HACS contract."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.validate_hacs_contract import CONTRACT_VERSION, validate_repository


@pytest.fixture
def contract_repo(tmp_path: Path) -> Path:
    integration = tmp_path / "custom_components" / "example_domain"
    integration.mkdir(parents=True)
    (tmp_path / "README.md").write_text("# Example\n")
    (tmp_path / "LICENSE").write_text("MIT\n")
    (tmp_path / "hacs.json").write_text(json.dumps({"name": "Example", "render_readme": True}))
    (integration / "__init__.py").write_text("")
    (integration / "config_flow.py").write_text("")
    (integration / "strings.json").write_text("{}")
    (integration / "manifest.json").write_text(
        json.dumps(
            {
                "domain": "example_domain",
                "version": "1.2.3",
                "codeowners": ["@owner"],
                "documentation": "https://example.com/docs",
                "issue_tracker": "https://example.com/issues",
                "requirements": ["example-lib==1.0.0"],
                "config_flow": True,
            }
        )
    )
    return tmp_path


def _rewrite_json(path: Path, change: Callable[[dict[str, object]], None]) -> None:
    content = json.loads(path.read_text())
    change(content)
    path.write_text(json.dumps(content))


def _manifest(root: Path) -> Path:
    return root / "custom_components/example_domain/manifest.json"


def test_repository_contract_is_versioned_and_current_checkout_passes() -> None:
    assert CONTRACT_VERSION == 1
    assert validate_repository(Path.cwd()) == []


def test_valid_contract_fixture_passes(contract_repo: Path) -> None:
    assert validate_repository(contract_repo) == []


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (lambda root: (root / "hacs.json").write_text("[]"), "JSON object"),
        (
            lambda root: _rewrite_json(root / "hacs.json", lambda data: data.update(extra=True)),
            "unsupported contract-v1 keys",
        ),
        (
            lambda root: _rewrite_json(_manifest(root), lambda data: data.update(domain="wrong")),
            "domain must match",
        ),
        (
            lambda root: _rewrite_json(_manifest(root), lambda data: data.update(version="1.2")),
            "valid SemVer",
        ),
        (
            lambda root: _rewrite_json(_manifest(root), lambda data: data.update(codeowners=[])),
            "nonempty list",
        ),
        (
            lambda root: _rewrite_json(
                _manifest(root), lambda data: data.update(documentation="http://example.com")
            ),
            "documentation must be a nonempty HTTPS URL",
        ),
        (
            lambda root: _rewrite_json(
                _manifest(root), lambda data: data.update(requirements=["example-lib>=1.0"])
            ),
            "exact == pins",
        ),
        (
            lambda root: (root / "custom_components/example_domain/config_flow.py").unlink(),
            "config_flow must match",
        ),
        (lambda root: (root / "README.md").unlink(), "README.md must exist"),
    ],
)
def test_invalid_contract_fixtures_fail(
    contract_repo: Path, mutation: Callable[[Path], object], expected: str
) -> None:
    mutation(contract_repo)
    assert any(expected in error for error in validate_repository(contract_repo))
