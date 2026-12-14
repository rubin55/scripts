#!/usr/bin/env python3
"""Manage prompts, skills and history for the known agents."""

import argparse
import os
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

# Configuration
#
# The agents we know about: where each keeps its user prompt file,
# skills directory and history paths, relative to the home directory.

HOME = Path.home()
PROMPT_DIR = HOME / "Source/Rubin/website/src/content"
PROMPT_FILE = PROMPT_DIR / "user-prompt.md"
SKILLS_DIR = HOME / "Documents/Rubin/Skills"

# History tables in opencode.db. Account, credential and kv tables stay.
OPENCODE_HISTORY_TABLES = (
    "event",
    "event_sequence",
    "instruction_blob",
    "instruction_entry",
    "instruction_state",
    "message",
    "part",
    "permission",
    "project",
    "project_directory",
    "session",
    "session_inbox",
    "session_message",
    "session_pending",
    "session_share",
    "session_v2",
    "todo",
    "workspace",
    "worktree",
)

AGENTS = {
    "agy": {
        "prompt": ".gemini/GEMINI.md",
        "skills": ".agents/skills",
        "history": [
            ".gemini/antigravity-cli/annotations",
            ".gemini/antigravity-cli/brain",
            ".gemini/antigravity-cli/conversations",
            ".gemini/antigravity-cli/implicit",
            ".gemini/antigravity-cli/presence",
            ".gemini/antigravity-cli/history.jsonl",
            ".gemini/antigravity-cli/conversation_summaries.db*",
            ".gemini/antigravity-cli/jetbox_summaries_proto.pb",
            ".gemini/antigravity-cli/cache/last_conversations.json",
            ".gemini/antigravity-cli/cache/conversation_metadata.json",
            ".gemini/antigravity-cli/log",
            ".gemini/antigravity-cli/cli.log",
            ".gemini/antigravity-cli/crashes",
            ".gemini/antigravity-cli/persistent_terminals",
        ],
    },
    "claude": {
        "prompt": ".claude/CLAUDE.md",
        "skills": ".claude/skills",
        "history": [
            ".claude/projects",
            ".claude/history.jsonl",
            ".claude/sessions",
            ".claude/session-env",
            ".claude/shell-snapshots",
            ".claude/paste-cache",
            ".claude/debug",
            ".claude/file-history",
            ".claude/plans",
            ".claude/todos",
            ".claude/tasks",
            ".claude/teams",
            ".claude/telemetry",
            ".claude/transcripts",
            ".claude/backups",
            ".claude/state",
            ".claude/stats-cache.json",
            ".claude.json.backup",
        ],
    },
    "codex": {
        "prompt": ".codex/AGENTS.md",
        "skills": ".agents/skills",
        "history": [
            ".codex/sessions",
            ".codex/archived_sessions",
            ".codex/history.jsonl",
            ".codex/session_index.jsonl*",
            ".codex/shell_snapshots",
            ".codex/log",
            ".codex/logs_*.sqlite*",
            ".codex/state_*.sqlite*",
            ".codex/thread_history_*.sqlite*",
            ".codex/memories_*.sqlite*",
            ".codex/goals_*.sqlite*",
            ".codex/queue_*.sqlite*",
            ".codex/.sqlite-maintenance.lock",
            ".codex/slash_command_usage.*",
            ".codex/tui-thread-reference-capabilities",
            ".codex/thread-writer-locks",
        ],
    },
    "maki": {
        "prompt": ".config/maki/AGENTS.md",
        "skills": ".agents/skills",
        "history": [
            ".local/state/maki/projects",
            ".local/state/maki/sessions/*.jsonl",
            ".local/state/maki/sessions/cwd_latest.json",
            ".local/state/maki/sessions/scan_cache.json",
            ".local/state/maki/sessions/locks",
        ],
    },
    "opencode": {
        "prompt": ".config/opencode/AGENTS.md",
        "skills": ".config/opencode/skills",
        "history": [
            ".local/share/opencode/storage",
            ".local/share/opencode/log",
            ".local/share/opencode/shell",
            ".local/share/opencode/snapshot",
            ".local/share/opencode/tool-output",
            ".local/share/opencode/repos",
            ".local/state/opencode/prompt-history.jsonl",
            ".local/state/opencode/session.json",
            ".local/state/opencode/latest/tui/directory-recents.json",
            ".local/state/opencode/latest/tui/tabs.json",
        ],
        "history_db": (".local/share/opencode/opencode.db", OPENCODE_HISTORY_TABLES),
    },
    "pi": {
        "prompt": ".pi/agent/APPEND_SYSTEM.md",
        "skills": ".pi/agent/skills",
        "history": [
            ".pi/agent/sessions",
            ".pi/lens/projects",
            ".pi/lens/logs",
            ".pi/lens/*.log",
        ],
    },
    "zed": {
        "prompt": ".config/zed/AGENTS.md",
        "skills": ".agents/skills",
    },
}


def print_table(headers, rows):
    if not rows:
        return
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    for row in [headers, ["-" * w for w in widths], *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())


def shorten(path):
    return str(path).replace(str(HOME), "~", 1)


# Prompts

FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)


def prompt_extra(name):
    # Agent-specific prompt additions, e.g. user-prompt-for-codex.md.
    for pattern in (f"user-prompt-{name}.md", f"user-prompt-for-{name}.md"):
        path = PROMPT_DIR / pattern
        if path.exists():
            return path
    return None


def note_body(path):
    # Read a note and drop its YAML front matter block.
    return FRONTMATTER.sub("", path.read_text(), count=1).strip("\n")


def prompt_content(name):
    parts = ["# User prompt", note_body(PROMPT_FILE)]
    extra = prompt_extra(name)
    if extra:
        title = f"## Additional user prompt for {name.capitalize()}"
        parts += [title, note_body(extra)]
    return "\n\n".join(parts) + "\n"


def prompts_list(args):
    rows = []
    for name, agent in AGENTS.items():
        extra = prompt_extra(name)
        rows.append(
            [name, shorten(HOME / agent["prompt"]), shorten(extra) if extra else "-"]
        )
    print_table(["agent", "prompt file", "extra prompt"], rows)
    return 0


def prompts_sync(args):
    for name, agent in AGENTS.items():
        content = prompt_content(name)
        target = HOME / agent["prompt"]
        if not target.parent.is_dir():
            continue
        target.write_text(content)
        print(f"synced {target}")
    return 0


# Skills


def skills_status(target):
    if target.is_symlink():
        link = Path(os.readlink(target))
        return "ok" if link == SKILLS_DIR else f"points to {link}"
    if target.is_dir():
        return "directory"
    if target.exists():
        return "file"
    return "missing"


def skills_list(args):
    rows = []
    for name, agent in AGENTS.items():
        target = HOME / agent["skills"]
        rows.append([name, shorten(target), skills_status(target)])
    print_table(["agent", "skills dir", "status"], rows)
    return 0


def skills_link(args):
    for target in dict.fromkeys(HOME / a["skills"] for a in AGENTS.values()):
        if not target.parent.is_dir():
            continue
        if target.is_dir() and not target.is_symlink():
            if any(target.iterdir()):
                print(
                    f"warn: {target} is a non-empty directory, skipping",
                    file=sys.stderr,
                )
                continue
            target.rmdir()
        if target.is_symlink() or target.exists():
            target.unlink()
        target.symlink_to(SKILLS_DIR)
        print(f"linked {target} -> {SKILLS_DIR}")
    return 0


# History

GLOB_CHARS = set("*?[")


def format_size(size):
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def path_size(path):
    if path.is_symlink() or not path.is_dir():
        return path.lstat().st_size
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            total += (Path(root) / name).lstat().st_size
    return total


def db_size(path):
    return sum(
        p.lstat().st_size
        for suffix in ("", "-wal", "-shm")
        if (p := Path(f"{path}{suffix}")).exists()
    )


def db_history_rows(path, tables):
    if not path.is_file():
        return 0
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        existing = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        return sum(
            conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            for table in tables
            if table in existing
        )


def purge_db(path, tables):
    if not path.is_file():
        return 0
    with closing(sqlite3.connect(path)) as conn:
        existing = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        removed = 0
        with conn:
            for table in tables:
                if table in existing:
                    removed += conn.execute(f'DELETE FROM "{table}"').rowcount
        if removed:
            conn.isolation_level = None
            conn.execute("VACUUM")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return removed


def history_agents(names):
    known = [name for name, agent in AGENTS.items() if "history" in agent]
    if not names or "all" in names:
        unknown = set(names) - {"all", *known}
        if unknown:
            raise ValueError(f"unknown agents: {', '.join(sorted(unknown))}")
        return known
    unknown = set(names) - set(known)
    if unknown:
        raise ValueError(f"unknown agents: {', '.join(sorted(unknown))}")
    return list(dict.fromkeys(names))


def history_paths(name):
    found = []
    for pattern in AGENTS[name]["history"]:
        if GLOB_CHARS & set(pattern):
            found.extend(sorted(HOME.glob(pattern)))
        else:
            path = HOME / pattern
            if path.is_symlink() or path.exists():
                found.append(path)
    return list(dict.fromkeys(found))


def history_entries(name):
    # Return (label, size) pairs for files, dirs and database tables.
    entries = [(shorten(path), path_size(path)) for path in history_paths(name)]
    if db := AGENTS[name].get("history_db"):
        path, tables = HOME / db[0], db[1]
        rows = db_history_rows(path, tables)
        if rows:
            entries.append((f"{shorten(path)} ({rows} rows)", db_size(path)))
    return sorted(entries)


def history_list(args):
    names = history_agents(args.agent)
    if args.verbose:
        rows = []
        for name in names:
            entries = history_entries(name)
            if not entries:
                rows.append([name, "-", "0 B"])
            for label, size in entries:
                rows.append([name, label, format_size(size)])
        print_table(["agent", "path", "size"], rows)
        return 0
    rows = []
    for name in names:
        entries = history_entries(name)
        total = sum(size for _, size in entries)
        rows.append([name, str(len(entries)), format_size(total)])
    print_table(["agent", "items", "size"], rows)
    return 0


def remove_path(path):
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def history_purge(args):
    names = history_agents(args.agent)
    for name in names:
        paths = history_paths(name)
        db = AGENTS[name].get("history_db")
        db_path, db_tables = (HOME / db[0], db[1]) if db else (None, ())
        db_rows = db_history_rows(db_path, db_tables) if db_path else 0
        if not paths and not db_rows:
            print(f"{name}: nothing to purge")
            continue
        for path in paths:
            if args.no_run:
                print(f"would remove {shorten(path)}")
            else:
                remove_path(path)
                print(f"removed {shorten(path)}")
        if db_rows:
            if args.no_run:
                print(f"would clear {db_rows} rows from {shorten(db_path)}")
            else:
                removed = purge_db(db_path, db_tables)
                print(f"cleared {removed} rows from {shorten(db_path)}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.set_defaults(func=lambda _: parser.print_help())
    groups = parser.add_subparsers(title="commands")

    def group(name, help):
        p = groups.add_parser(name, help=help, description=help)
        p.set_defaults(func=lambda _: p.print_help())
        return p.add_subparsers(title="commands")

    prompts = group("prompts", "user prompt files per agent")
    prompts.add_parser("list", help="list agents and their prompt files").set_defaults(
        func=prompts_list
    )
    prompts.add_parser("sync", help="copy the user prompt to each agent").set_defaults(
        func=prompts_sync
    )

    skills = group("skills", "skills directories per agent")
    skills.add_parser(
        "list", help="list agents and their skills directories"
    ).set_defaults(func=skills_list)
    skills.add_parser(
        "link", help="link the skills directory into each agent"
    ).set_defaults(func=skills_link)

    history = group("history", "history files and databases per agent")
    supported = ", ".join(name for name, agent in AGENTS.items() if "history" in agent)
    cmd = history.add_parser("list", help="list stored history per agent")
    cmd.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="show each matching path",
    )
    cmd.add_argument(
        "agent",
        nargs="*",
        help=f"agents to list: all, or one or more of {supported}",
    )
    cmd.set_defaults(func=history_list)
    cmd = history.add_parser("purge", help="delete stored history for agents")
    cmd.add_argument(
        "-n",
        "--no-run",
        action="store_true",
        help="print what would be removed without deleting anything",
    )
    cmd.add_argument(
        "agent",
        nargs="+",
        help=f"agents to purge: all, or one or more of {supported}",
    )
    cmd.set_defaults(func=history_purge)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, sqlite3.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
