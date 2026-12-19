#!/usr/bin/env python3
"""update-packages: pull the package repositories that have updates.

Finds the git repositories two levels below ~/Packaging/Build, such as
others/foo, and gives each to nvchecker. For an AUR repository,
nvchecker gets the version that the AUR shows. It is an update when
vercmp finds it newer than the version in the .SRCINFO of the last
fetched commit. After a push, the AUR can show the old version for
some minutes, so an older version is not an update. For a repository
on another remote, such as Codeberg, nvchecker gets the commit of the
remote HEAD. It is an update when it is not the last fetched commit.

nvchecker shows each error, and update-packages shows each update.
Then update-packages runs git pull in each repository with an update,
and prints its path. It also does this when HEAD does not contain the
last fetched commit, which occurs when a git pull fetched but did not
merge. With --dry-run, it only prints the paths. build-packages.sh
accepts a file with these paths.

Usage:
  update-packages.py [-n] > updated.list
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path.home() / "Packaging" / "Build"
AUR = "aur.archlinux.org"


def git(repo, *args):
    """Output of a git command in a repository, or None on an error."""
    r = subprocess.run(
        ["git", "-C", str(repo), *args], check=False, capture_output=True, text=True
    )
    return r.stdout.strip() if r.returncode == 0 else None


def srcinfo(text):
    """First value of each key in a .SRCINFO."""
    info = {}
    for line in text.splitlines():
        key, _, value = line.strip().partition(" = ")
        info.setdefault(key, value)
    return info


def entry(repo):
    """nvchecker entry and fetched version of a repository, or None."""
    url = git(repo, "remote", "get-url", "origin")
    if url is None:
        return None
    if AUR not in url:
        rev = git(repo, "rev-parse", "@{u}")
        if rev is None:
            return None
        return {"source": "git", "git": url, "use_commit": True}, rev
    text = git(repo, "show", "@{u}:.SRCINFO")
    if text is None:
        return None
    info = srcinfo(text)
    version = f"{info['pkgver']}-{info['pkgrel']}"
    if "epoch" in info:
        version = f"{info['epoch']}:{version}"
    return {"source": "aur", "aur": info["pkgname"]}, version


def config(entries):
    """nvchecker config in TOML for these entries."""
    # Codeberg resets SSH connections when there are too many at once.
    lines = [
        "[__config__]",
        "max_concurrency = 4",
        'oldver = "old.json"',
        'newver = "new.json"',
    ]
    for name, conf in entries.items():
        lines.append(f"\n[{json.dumps(name)}]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in conf.items()]
    return "\n".join(lines) + "\n"


def check(entries):
    """Versions that nvchecker finds, by entry name."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "nvchecker.toml").write_text(config(entries))
        cmd = ["nvchecker", "-l", "warning", "-c", str(tmp / "nvchecker.toml")]
        if subprocess.run(cmd, check=False).returncode != 0:
            sys.exit("update-packages: nvchecker failed")
        new = json.loads((tmp / "new.json").read_text())["data"]
    return {n: r["version"] for n, r in new.items()}


def newer(version, old, source):
    """True when nvchecker found a newer version than the fetched one."""
    if source != "aur":
        return version != old
    cmd = ["vercmp", version, old]
    r = subprocess.run(cmd, check=False, capture_output=True, text=True)
    return int(r.stdout) > 0


def parse_args():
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


def main():
    args = parse_args()
    entries, versions = {}, {}
    for repo in sorted(p.parent for p in ROOT.glob("*/*/.git")):
        name = str(repo.relative_to(ROOT))
        found = entry(repo)
        if found is None:
            print(f"{name}: no upstream version", file=sys.stderr)
            continue
        entries[name], versions[name] = found

    failed = []
    for name, version in sorted(check(entries).items()):
        repo = ROOT / name
        old = versions[name]
        if newer(version, old, entries[name]["source"]):
            print(f"{name}: {old} -> {version}", file=sys.stderr)
        # A failed pull can fetch but not merge, so also check HEAD.
        elif git(repo, "merge-base", "--is-ancestor", "@{u}", "HEAD") is None:
            print(f"{name}: fetched, not merged", file=sys.stderr)
        else:
            continue
        cmd = ["git", "-C", str(repo), "pull", "--quiet"]
        if args.dry_run or subprocess.run(cmd, check=False).returncode == 0:
            print(repo)
        else:
            failed.append(name)

    for name in failed:
        print(f"{name}: git pull failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
