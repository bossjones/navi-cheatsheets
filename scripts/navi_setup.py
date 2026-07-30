#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Bootstrap navi for this cheatsheet repo.

Writes ``~/.config/navi/config.yaml`` and registers ``bossjones/navi-cheatsheets``
with navi. Requires ``navi`` to already be on ``PATH`` -- this script never
installs anything itself.

    uv run scripts/navi_setup.py

An existing config is copied to ``config.yaml.bak.<timestamp>`` before being
replaced, so re-running is non-destructive. Pass ``--force`` to skip the
confirmation prompt.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = "bossjones/navi-cheatsheets"
DEFAULT_CHEATS_DIR = "~/.local/share/navi/cheats"
DEFAULT_CONFIG = "~/.config/navi/config.yaml"
FINDER_OVERRIDES = "--height 60% --layout=reverse --border"


def _is_interactive() -> bool:
    """Whether we can prompt the user. Split out so tests can override it."""
    return sys.stdin.isatty()


def config_path() -> Path:
    """navi reads $NAVI_CONFIG, falling back to ~/.config/navi/config.yaml."""
    import os

    override = os.environ.get("NAVI_CONFIG")
    if override:
        return Path(override)
    return Path(DEFAULT_CONFIG).expanduser()


def build_config(extra_paths: Sequence[str] = ()) -> dict[str, Any]:
    """Assemble the config document. Pure -- does no I/O."""
    paths: list[str] = []
    for raw in [DEFAULT_CHEATS_DIR, *extra_paths]:
        expanded = str(Path(raw).expanduser())
        if expanded not in paths:
            paths.append(expanded)

    return {
        "cheats": {"paths": paths},
        "style": {
            "tag": {"color": "blue"},
            "comment": {"color": "white"},
            "snippet": {"color": "green"},
        },
        "finder": {"overrides": FINDER_OVERRIDES},
    }


def backup_existing(path: Path) -> Path | None:
    """Copy ``path`` aside to a timestamped sibling. None if it doesn't exist."""
    if not path.exists():
        return None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak.{stamp}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{stamp}-{counter}")
        counter += 1

    shutil.copy2(path, candidate)
    return candidate


def write_config(path: Path, config: dict[str, Any]) -> Path | None:
    """Write ``config`` to ``path``, backing up whatever was there first."""
    import yaml

    backup = backup_existing(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config, sort_keys=False, default_flow_style=False))
    return backup


def add_repo(repo: str = REPO) -> None:
    """Register a cheatsheet repo with navi."""
    subprocess.run(["navi", "repo", "add", repo], check=True)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing config without prompting",
    )
    parser.add_argument(
        "--cheats-path",
        action="append",
        default=[],
        metavar="PATH",
        help="extra cheatsheet directory to add (repeatable)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)

    if shutil.which("navi") is None:
        print("navi is not on your PATH. Install it first:")
        print()
        print("    brew install navi")
        print()
        print("Other platforms: https://github.com/denisidoro/navi/blob/master/docs/installation/README.md")
        return 1

    target = config_path()

    if target.exists() and not args.force and _is_interactive():
        answer = input(f"{target} exists. Back it up and replace it? [y/N] ")
        if answer.strip().lower() not in {"y", "yes"}:
            print("Aborted; nothing was changed.")
            return 1

    backup = write_config(target, build_config(args.cheats_path))
    if backup is not None:
        print(f"Backed up previous config to {backup}")
    print(f"Wrote {target}")

    add_repo()
    print(f"Registered {REPO} with navi. Run `navi` to start browsing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
