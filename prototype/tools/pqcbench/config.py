"""Loading of tools/config/*.toml."""
from __future__ import annotations

import tomllib
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def load(name: str, path: Path | None = None) -> dict:
    p = Path(path) if path else CONFIG_DIR / f"{name}.toml"
    with open(p, "rb") as f:
        return tomllib.load(f)


def boards(path: Path | None = None) -> dict:
    return load("boards", path).get("boards", {})


def limits(path: Path | None = None) -> dict:
    return load("limits", path)


def links(path: Path | None = None) -> dict:
    return load("links", path).get("links", {})
