#!/usr/bin/env python3
# pyright: reportUnusedCallResult=false
"""update-packages: pull the package repositories that have updates.

Finds the git repositories two levels below ~/Packaging/Build, such as
others/foo, and gives each to nvchecker. For an AUR repository,
nvchecker gets the version that the AUR shows. It is an update when
vercmp finds it newer than the version in the .SRCINFO of the last
fetched commit. After a push, the AUR can show the old version for
some minutes, so an older version is not an update. For a repository
on another remote, such as Codeberg, nvchecker gets the commit of the
remote HEAD. It is an update when it is not the last fetched commit.

The script pulls each update and retries any fetch that did not merge.
It shows progress and the result of each pull on stderr. Update skipped
packages by hand. Redirect stdout to save the paths of updated packages
for build-packages.sh. With --dry-run, the list contains all proposed
updates and the script does not pull.

Usage:
  update-packages.py [-n] > updated.list
"""

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO, cast

ROOT = Path.home() / "Packaging" / "Build"
AUR = "aur.archlinux.org"

# nvchecker config of one entry.
type Conf = dict[str, str | bool]


def git(repo: Path, *args: str) -> str | None:
    """Output of a git command in a repository, or None on an error."""
    r = subprocess.run(
        ["git", "-C", str(repo), *args], check=False, capture_output=True, text=True
    )
    return r.stdout.strip() if r.returncode == 0 else None


def srcinfo(text: str) -> dict[str, str]:
    """First value of each key in a .SRCINFO."""
    info: dict[str, str] = {}
    for line in text.splitlines():
        key, _, value = line.strip().partition(" = ")
        info.setdefault(key, value)
    return info


def entry(repo: Path, ref: str = "@{u}") -> tuple[Conf, str] | None:
    """nvchecker entry and version at the given Git reference, or None."""
    url = git(repo, "remote", "get-url", "origin")
    if url is None:
        return None
    if AUR not in url:
        rev = git(repo, "rev-parse", ref)
        if rev is None:
            return None
        return {"source": "git", "git": url, "use_commit": True}, rev
    text = git(repo, "show", f"{ref}:.SRCINFO")
    if text is None:
        return None
    info = srcinfo(text)
    version = f"{info['pkgver']}-{info['pkgrel']}"
    if "epoch" in info:
        version = f"{info['epoch']}:{version}"
    return {"source": "aur", "aur": info["pkgname"]}, version


def config(entries: dict[str, Conf]) -> str:
    """nvchecker config in TOML for these entries."""
    # Codeberg resets SSH connections when there are too many at once.
    lines = ["[__config__]", "max_concurrency = 4"]
    for name, conf in entries.items():
        lines.append(f"\n[{json.dumps(name)}]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in conf.items()]
    return "\n".join(lines) + "\n"


def check(entries: dict[str, Conf], total: int) -> Iterator[tuple[str, str]]:
    """Yield each version and count the package after processing it."""
    if not entries:
        return
    count = total - len(entries)
    interactive = sys.stderr.isatty()

    def progress() -> None:
        if interactive and count < total:
            print(
                f"{count} of {total} packages considered",
                end="\r",
                file=sys.stderr,
                flush=True,
            )

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "nvchecker.toml"
        path.write_text(config(entries))
        # Keep warnings on stderr and read each result from stdout.
        cmd = ["nvchecker", "--logger", "both", "-l", "warning", "-c", str(path)]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
            progress()
            for line in cast(TextIO, proc.stdout):
                event = cast(dict[str, str], json.loads(line))
                if event["event"] in ("updated", "up-to-date"):
                    yield event["name"], event["version"]
                elif event["event"] != "no-result":
                    continue
                count += 1
                progress()
        if proc.returncode != 0:
            sys.exit("update-packages: nvchecker failed")


def newer(version: str, old: str, aur: bool) -> bool:
    """True when nvchecker found a newer version than the fetched one."""
    if not aur:
        return version != old
    cmd = ["vercmp", version, old]
    r = subprocess.run(cmd, check=False, capture_output=True, text=True)
    return int(r.stdout) > 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Pull the package repositories that have updates."
    )
    ap.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="only print the repositories with updates",
    )
    return ap.parse_args()


def main() -> int:
    dry_run = cast(bool, parse_args().dry_run)
    entries: dict[str, Conf] = {}
    versions: dict[str, str] = {}
    names = sorted(str(p.parent.relative_to(ROOT)) for p in ROOT.glob("*/*/.git"))
    for name in names:
        found = entry(ROOT / name)
        if found is None:
            print(f"{name}: no upstream version", file=sys.stderr)
            continue
        entries[name], versions[name] = found

    total = len(names)
    failed = False
    for name, version in check(entries, total):
        repo = ROOT / name
        old = versions[name]
        if not newer(version, old, entries[name]["source"] == "aur"):
            # A failed pull can fetch an update without merging it.
            if git(repo, "merge-base", "--is-ancestor", "@{u}", "HEAD") is not None:
                continue
            version = old
            head = entry(repo, "HEAD")
            old = head[1] if head else "unknown"

        if dry_run:
            status = "dry run"
        elif git(repo, "pull", "--quiet") is None:
            status = "skipped"
            failed = True
        else:
            status = "updated"
        if sys.stderr.isatty():
            print("\033[K", end="", file=sys.stderr)
        print(f"{name}: {old} -> {version} ({status})", file=sys.stderr)
        if status != "skipped" and not sys.stdout.isatty():
            print(repo)

    print(f"{total} of {total} packages considered", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
