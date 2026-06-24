#!/usr/bin/env bash
# ADUB installer — pipx-first (Ubuntu / Kali / Parrot OS), manual fallback.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
MARKER_DIR="$HOME/.local/share/adub"
MARKER_FILE="$MARKER_DIR/install-method"
MANUAL=0

usage() {
    cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Install ADUB (Active Directory Username Builder) for the current user.

Options:
  --manual    Skip pipx and install a ~/.local wrapper script instead
  -h, --help  Show this help message

Environment:
  PREFIX      Target prefix for manual install (default: ~/.local)

Recommended on Ubuntu, Kali Linux, and Parrot OS:
  sudo apt update
  sudo apt install -y python3 python3-venv pipx
  pipx ensurepath
  # reopen your shell, then run ./install.sh
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --manual)
            MANUAL=1
            shift
            ;;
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

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is not installed." >&2
    echo "On Ubuntu / Kali / Parrot OS: sudo apt install -y python3" >&2
    exit 1
fi

python3 - <<'PY' || { echo "Error: Python 3.10 or newer is required." >&2; exit 1; }
import sys
if sys.version_info < (3, 10):
    sys.exit(1)
PY

mkdir -p "$MARKER_DIR"

install_with_pipx() {
    echo "Installing ADUB with pipx..."
    pipx install --force "$SCRIPT_DIR"
    pipx ensurepath >/dev/null 2>&1 || true
    echo "pipx" >"$MARKER_FILE"
    echo ""
    echo "ADUB installed via pipx."
    echo "  Command: adub"
    echo "  Location: $(command -v adub 2>/dev/null || echo '~/.local/bin/adub')"
}

install_manual() {
    local lib_dir="$PREFIX/lib/adub"
    local bin_dir="$PREFIX/bin"
    local bin_path="$bin_dir/adub"

    echo "Installing ADUB manually to $PREFIX..."
    mkdir -p "$lib_dir" "$bin_dir"
    install -m 644 "$SCRIPT_DIR/adub.py" "$lib_dir/adub.py"
    cat >"$bin_path" <<EOF
#!/usr/bin/env bash
exec python3 "$lib_dir/adub.py" "\$@"
EOF
    chmod 755 "$bin_path"
    echo "manual" >"$MARKER_FILE"
    echo ""
    echo "ADUB installed manually."
    echo "  Command: $bin_path"
}

print_pipx_hint() {
    cat <<'EOF'

pipx was not found. ADUB recommends pipx on Debian-based systems (Ubuntu, Kali, Parrot OS).

Install pipx, then re-run ./install.sh:

  sudo apt update
  sudo apt install -y python3 python3-venv pipx
  pipx ensurepath

Reopen your shell (or run: source ~/.bashrc) and run ./install.sh again.

Avoid: sudo pip install (modifies system Python; not recommended).

EOF
}

check_path() {
    case ":$PATH:" in
        *":$PREFIX/bin:"*) return 0 ;;
    esac
    echo "Note: $PREFIX/bin is not on your PATH."
    echo "Add this to ~/.bashrc or ~/.zshrc:"
    echo "  export PATH=\"$PREFIX/bin:\$PATH\""
    echo "Then run: source ~/.bashrc  # or source ~/.zshrc"
}

if [[ "$MANUAL" -eq 1 ]]; then
    install_manual
    check_path
    exit 0
fi

if command -v pipx >/dev/null 2>&1; then
    install_with_pipx
    check_path
    echo ""
    echo "Verify: adub --version"
    exit 0
fi

print_pipx_hint
install_manual
check_path
echo ""
echo "Verify: $PREFIX/bin/adub --version"
