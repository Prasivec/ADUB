#!/usr/bin/env bash
# ADUB uninstaller — removes pipx and manual installs.
set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
MARKER_FILE="$HOME/.local/share/adub/install-method"

usage() {
    cat <<'EOF'
Usage: ./uninstall.sh [OPTIONS]

Remove ADUB from the current user environment.

Options:
  -h, --help  Show this help message

Environment:
  PREFIX      Prefix used for manual install (default: ~/.local)
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

removed=0

if [[ -f "$MARKER_FILE" ]]; then
    method="$(tr -d '[:space:]' <"$MARKER_FILE")"
    if [[ "$method" == "pipx" ]] && command -v pipx >/dev/null 2>&1; then
        if pipx list 2>/dev/null | grep -q 'package adub'; then
            echo "Removing ADUB pipx package..."
            pipx uninstall adub
            removed=1
        fi
    fi
elif command -v pipx >/dev/null 2>&1 && pipx list 2>/dev/null | grep -q 'package adub'; then
    echo "Removing ADUB pipx package..."
    pipx uninstall adub
    removed=1
fi

manual_bin="$PREFIX/bin/adub"
manual_lib="$PREFIX/lib/adub"

if [[ -f "$manual_bin" ]]; then
    echo "Removing manual install: $manual_bin"
    rm -f "$manual_bin"
    removed=1
fi

if [[ -d "$manual_lib" ]]; then
    echo "Removing manual install: $manual_lib"
    rm -rf "$manual_lib"
    removed=1
fi

rm -f "$MARKER_FILE"
rmdir "$HOME/.local/share/adub" 2>/dev/null || true

if [[ "$removed" -eq 0 ]]; then
    echo "ADUB does not appear to be installed."
else
    echo "ADUB uninstalled."
fi
