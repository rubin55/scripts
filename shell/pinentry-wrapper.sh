#!/bin/sh

# Use the terminal on request or when no display is available.
if [ "$PINENTRY_USER_DATA" = tty ] ||
   [ -z "$DISPLAY$WAYLAND_DISPLAY" ]; then
  exec /usr/bin/pinentry-curses "$@"
fi

exec /usr/bin/pinentry-gnome3 "$@"
