#!/bin/sh

# Use a terminal pinentry when the gpg client asks for one.
if [ "$PINENTRY_USER_DATA" = tty ]; then
  exec /usr/bin/pinentry-curses "$@"
fi

exec /usr/bin/pinentry-gnome3 "$@"
