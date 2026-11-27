#!/bin/sh
set -eu
umask 077
source_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
command -v rclone >/dev/null
/usr/bin/python3 -c 'import sys; assert sys.version_info >= (3, 11)'
install -d -m 700 "$HOME/.local/state/sces-rclone" "$HOME/.local/state/sces-rclone/reserved"
install -d "$HOME/.local/libexec" "$HOME/.config/systemd/user"
install -m 700 "$source_dir/sces-rclone-transfer.py" "$HOME/.local/libexec/"
install -m 600 "$source_dir/sces-rclone.service" "$HOME/.config/systemd/user/"
