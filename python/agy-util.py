#!/usr/bin/env python3
"""Manage trusted workspaces and MCP servers for Antigravity CLI."""

import argparse
import json
import os
import sys
import tempfile
import tomllib
from pathlib import Path

TRUST_KEY = "trustedWorkspaces"
TOOL = "agy"


def settings_path():
    return Path("~/.gemini/antigravity-cli/settings.json").expanduser()


def mcp_config_path():
    return Path("~/.gemini/config/mcp_config.json").expanduser()


def trusted_dirs_path():
    return Path("~/.trusted-dirs.toml").expanduser()


def load_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_json(path):
    if not path.is_file():
        return {}
    with open(path) as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")  # noqa: TRY004
    return data


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_file(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def write_file(path, text):
    fd, temporary = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def print_table(headers, rows):
    if not rows:
        return
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    for row in [headers, ["-" * w for w in widths], *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())


# MCP servers
#
# Antigravity CLI stores global MCP servers in
# ~/.gemini/config/mcp_config.json under "mcpServers". A server is
# enabled unless "disabled" is true.


def mcp_servers(config):
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("mcpServers must be a JSON object")  # noqa: TRY004
    return {
        name: server for name, server in servers.items() if isinstance(server, dict)
    }


def server_states(names, enable, disable):
    # Map server names to enabled. A server name wins over all.
    if both := set(enable) & set(disable):
        raise ValueError(f"both enabled and disabled: {', '.join(sorted(both))}")
    if unknown := {*enable, *disable} - {"all", *names}:
        raise ValueError(f"unknown MCP servers: {', '.join(sorted(unknown))}")
    states = {}
    for words, state in ((enable, True), (disable, False)):
        if "all" in words:
            states = dict.fromkeys(names, state)
    for words, state in ((enable, True), (disable, False)):
        states.update(dict.fromkeys(set(words) - {"all"}, state))
    return states


def mcp_list(_):
    servers = mcp_servers(load_json(mcp_config_path()))
    rows = []
    for name, server in sorted(servers.items()):
        status = "disabled" if server.get("disabled") else "enabled"
        if "command" in server:
            kind, target = "stdio", str(server["command"])
        elif url := server.get("url") or server.get("serverUrl"):
            kind, target = "http", str(url)
        else:
            kind, target = "-", "-"
        rows.append([name, kind, status, target])
    print_table(["name", "type", "status", "target"], rows)
    return 0


def mcp_config(args):
    if not args.enable and not args.disable:
        raise ValueError("give servers to change with -e or -d")
    path = mcp_config_path()
    config = load_json(path)
    servers = mcp_servers(config)
    states = server_states(list(servers), args.enable, args.disable)
    changed = False
    for name, state in states.items():
        server = servers[name]
        if (not server.get("disabled", False)) != state:
            if state:
                server.pop("disabled", None)
            else:
                server["disabled"] = True
            changed = True
    if not changed:
        print(f"config: {path} is up to date")
        return 0
    save_json(path, config)
    print(f"config: updated {path}")
    return 0


# Trust roots
#
# Antigravity CLI stores trusted directories as a list of absolute
# paths in trustedWorkspaces inside ~/.gemini/antigravity-cli/settings.json.
#
# ~/.trusted-dirs.toml has tables per tool: "*" for all tools, or a
# tool name such as "agy". ["*".trusted-dirs] maps a dir to a depth.
# Tool tables win over "*" tables.


def trusted_dirs_layers():
    # Return the "*" and the tool tables of ~/.trusted-dirs.toml.
    data = load_toml(trusted_dirs_path())
    layers = [data.get("*", {}), data.get(TOOL, {})]
    if not all(isinstance(layer, dict) for layer in layers):
        raise ValueError(f'trusted-dirs.toml: "*" and {TOOL} must be tables')
    return layers


def expand_trusted_dirs(layers):
    table = {}
    for layer in layers:
        part = layer.get("trusted-dirs", {})
        if not isinstance(part, dict):
            # A bad config file is a value error, main catches only those.
            raise ValueError("trusted-dirs must be a table")  # noqa: TRY004
        table |= part
    if not table:
        raise ValueError('trusted-dirs.toml needs a ["*".trusted-dirs] table')
    entries = []
    for raw_path, depth in table.items():
        if not isinstance(raw_path, str) or not raw_path.startswith("/"):
            raise ValueError(f"trust path must be absolute: {raw_path!r}")
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            raise ValueError(f"depth must be a non-negative integer: {raw_path!r}")
        current = [Path(raw_path).resolve(strict=True)]
        for _ in range(depth):
            current = sorted(
                child
                for directory in current
                if directory.is_dir()
                for child in directory.iterdir()
                if child.is_dir()
                and not child.is_symlink()
                and not child.name.startswith(".")
            )
        entries.extend(current)
    return entries


def trust_list(_):
    workspaces = load_json(settings_path()).get(TRUST_KEY, [])
    if not isinstance(workspaces, list):
        raise ValueError(f"{TRUST_KEY} must be a JSON array")  # noqa: TRY004
    rows = [[str(path)] for path in sorted(workspaces)]
    print_table(["path"], rows)
    return 0


def trust_generate(args):
    layers = trusted_dirs_layers()
    entries = expand_trusted_dirs(layers)
    directories = sorted({os.path.normpath(d) for d in entries})
    if args.no_run:
        print(*directories, sep="\n")
        print(f"generate: {len(directories)} trust roots")
        return 0
    path = settings_path()
    settings = load_json(path)
    if directories:
        settings[TRUST_KEY] = directories
    else:
        settings.pop(TRUST_KEY, None)
    save_json(path, settings)
    print(f"generate: wrote {len(directories)} trust roots to {path}")
    return 0


def trust_purge(_):
    path = settings_path()
    settings = load_json(path)
    removed = len(settings.pop(TRUST_KEY, []))
    save_json(path, settings)
    print(f"purge: removed {removed} trust roots from {path}")
    return 0


# Completion
#
# The case patterns match the words before the cursor. Deeper commands
# come first, so the first match is the most specific one. Values for
# --enable and --disable come from "completion LINE". Server names can
# hold spaces, so each value is escaped with printf %q before matching.

BASH_COMPLETION = """\
_agy_util() {
    local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]}
    local line=${COMP_LINE:0:COMP_POINT} path="" word words value
    local re=' (-e|--enable|-d|--disable) +((\\\\ |[^ ])*)$'
    if [[ $line =~ $re ]]; then
        local typed=${BASH_REMATCH[2]}
        COMPREPLY=()
        while IFS= read -r value; do
            printf -v value %%q "$value"
            [[ $value == "$typed"* ]] || continue
            # Bash splits cur at COMP_WORDBREAKS, so remove the text before it.
            COMPREPLY+=("${value#"${typed%%"$cur"}"}")
        done < <(%(prog)s completion "$line" 2>/dev/null)
        return
    fi
    case $prev in
        %(value_options)s) compopt -o default; COMPREPLY=(); return ;;
    esac
    for word in "${COMP_WORDS[@]:1:COMP_CWORD-1}"; do
        path+="$word "
    done
    case $path in
%(cases)s
    esac
    COMPREPLY=($(compgen -W "$words" -- "$cur"))
}
complete -F _agy_util %(prog)s
"""


def bash_completion(parser):
    cases, value_options = [], set()

    def walk(p, path):
        words = []
        for action in p._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    walk(sub, f"{path}{name} ")
                    words.append(name)
            else:
                words += action.option_strings
                if action.nargs != 0:
                    value_options.update(action.option_strings)
        cases.append(f'        "{path}"*) words="{" ".join(words)}" ;;')

    walk(parser, "")
    return BASH_COMPLETION % {
        "value_options": "|".join(sorted(value_options)),
        "cases": "\n".join(cases),
        "prog": parser.prog,
    }


def option_values(_):
    names = sorted(mcp_servers(load_json(mcp_config_path())))
    return ["all", *names]


def completion(parser, line):
    if line is None:
        print(bash_completion(parser), end="")
    else:
        print(*option_values(line), sep="\n")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.set_defaults(func=lambda _: parser.print_help())
    groups = parser.add_subparsers(title="commands")

    def group(name, help):
        p = groups.add_parser(name, help=help, description=help)
        p.set_defaults(func=lambda _: p.print_help())
        return p.add_subparsers(title="commands")

    mcp = group("mcp-servers", "MCP servers in ~/.gemini/config/mcp_config.json")
    mcp.add_parser("list", help="list MCP servers and their status").set_defaults(
        func=mcp_list
    )
    cmd = mcp.add_parser("config", help="enable or disable MCP servers")
    cmd.add_argument(
        "-e",
        "--enable",
        action="append",
        default=[],
        metavar="NAME",
        help="enable this MCP server, or all (repeatable)",
    )
    cmd.add_argument(
        "-d",
        "--disable",
        action="append",
        default=[],
        metavar="NAME",
        help="disable this MCP server, or all (repeatable)",
    )
    cmd.set_defaults(func=mcp_config)

    trust = group("trust-roots", "trusted workspace entries")
    trust.add_parser("list", help="list trusted workspaces").set_defaults(
        func=trust_list
    )
    cmd = trust.add_parser(
        "generate", help="generate trusted workspaces from ~/.trusted-dirs.toml"
    )
    cmd.add_argument(
        "-n",
        "--no-run",
        action="store_true",
        help="print roots without writing the settings file",
    )
    cmd.set_defaults(func=trust_generate)
    trust.add_parser("purge", help="remove all trusted workspaces").set_defaults(
        func=trust_purge
    )

    cmd = groups.add_parser("completion", help="print a bash completion script")
    cmd.add_argument(
        "line", nargs="?", help="print the values for the option at the end of LINE"
    )
    cmd.set_defaults(func=lambda args: completion(parser, args.line))

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
