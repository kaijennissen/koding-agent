"""The sbx kit descriptor must claim the version that pyproject.toml declares."""

import tomllib
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_kit_version_matches_pyproject() -> None:
    descriptor = cast(
        dict[str, Any], yaml.safe_load((ROOT / "koding-agent.yaml").read_text())
    )
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]

    claimed = descriptor["args"]["version"]["default"]

    assert claimed == project["version"], (
        "koding-agent.yaml args.version.default must equal pyproject.toml "
        f"version ({claimed} != {project['version']}); see docs/sbx-kit.md"
    )
