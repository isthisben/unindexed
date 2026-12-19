#!/usr/bin/env python3
"""Install the self-contained skill in one user or project skills directory."""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def install(skills_dir):
    source = ROOT / "skills" / "unindexed"
    dest = skills_dir.expanduser() / source.name
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"refusing to overwrite {dest}")
    if any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("the skill source contains a symlink")
    shutil.copytree(
        source,
        dest,
        ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "*.egg-info", ".DS_Store", ".ruff_cache"
        ),
    )
    shutil.copyfile(ROOT / "LICENSE", dest / "LICENSE")
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=Path.home() / ".agents/skills",
        help="parent directory of the new unindexed folder (default ~/.agents/skills)",
    )
    dest = install(parser.parse_args().skills_dir)
    print(f"Installed {dest}")
    print("Use $unindexed in Codex.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"Installation stopped. {error}")
