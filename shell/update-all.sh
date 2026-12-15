#!/bin/bash

separator() { local s="-- $1 "; local p; p=$(printf '%*s' $(($(tput cols)-${#s}))); printf "\n\e[31m%s%s\e[0m\n\n" "$s" "${p// /-}"; }

separator android
"$ANDROID_HOME"/cmdline-tools/latest/bin/android sdk update

separator rust
/usr/bin/rustup upgrade

separator flutter
/usr/bin/git -C ~/.local/share/flutterup checkout -- .
/usr/bin/flutterup upgrade

separator doom
~/.emacs.d/bin/doom upgrade

separator "neovim ($USER)" 
/usr/bin/nvim --headless "+lua vim.pack.update(nil, { force = true })" +qa
/usr/bin/nvim --headless -c "lua require('nvim-treesitter').update():wait()" +qa
echo ''

separator "neovim (root)" 
sudo /usr/bin/nvim --headless "+lua vim.pack.update(nil, { force = true })" +qa
sudo /usr/bin/nvim --headless -c "lua require('nvim-treesitter').update():wait()" +qa
echo ''

separator helix
/usr/bin/helix -g fetch
helix -g build

separator aimap
~/Source/Rubin/scripts/python/aimap.py -uv > /dev/null

separator agent-util
~/Source/Rubin/scripts/python/agent-util.py prompts sync
~/Source/Rubin/scripts/python/agent-util.py skills link
~/Source/Rubin/scripts/python/agent-util.py history purge all

separator codex-util
~/Source/Rubin/scripts/python/codex-util.py model-catalogs update
~/Source/Rubin/scripts/python/codex-util.py trust-roots purge
~/Source/Rubin/scripts/python/codex-util.py trust-roots generate

separator claude-util
~/Source/Rubin/scripts/python/claude-util.py trust-roots purge
~/Source/Rubin/scripts/python/claude-util.py trust-roots generate -e 'claude.ai Claude Docs'

separator agy-util
~/Source/Rubin/scripts/python/agy-util.py trust-roots purge
~/Source/Rubin/scripts/python/agy-util.py trust-roots generate

separator pacman
/usr/bin/sudo pacman -Syu

separator haskell
/usr/bin/ghcup tui
