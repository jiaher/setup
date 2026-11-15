#!/usr/bin/env bash
set -euo pipefail

DRY_RUN=0
while (($#)); do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            ;;
        -h|--help)
            echo "Usage: $0 [--dry-run]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            echo "Usage: $0 [--dry-run]" >&2
            exit 2
            ;;
    esac
    shift
done

run() {
    if (( DRY_RUN )); then
        printf 'DRY RUN:'
        printf ' %q' "$@"
        printf '\n'
    else
        "$@"
    fi
}

if (( DRY_RUN )); then
    echo "Starting setup dry run (no changes will be made)"
elif [[ "$(uname -s)" != "Darwin" ]]; then
    echo "This setup script is only for macOS." >&2
    exit 1
else
    echo "Starting setup"
fi

if (( DRY_RUN )); then
    if ! command -v xcode-select >/dev/null 2>&1 || ! xcode-select -p >/dev/null 2>&1; then
        run xcode-select --install
        echo "DRY RUN: setup would pause for Command Line Tools installation and require a rerun."
    else
        echo "DRY RUN: Xcode Command Line Tools are available."
    fi
elif ! xcode-select -p >/dev/null 2>&1; then
    echo "Installing the Xcode Command Line Tools..."
    run xcode-select --install
    echo "Complete the Command Line Tools installation, then rerun this script."
    exit 0
fi

if command -v brew >/dev/null 2>&1; then
    BREW_BIN="$(command -v brew)"
elif [[ -x /opt/homebrew/bin/brew ]]; then
    BREW_BIN="/opt/homebrew/bin/brew"
elif [[ -x /usr/local/bin/brew ]]; then
    BREW_BIN="/usr/local/bin/brew"
else
    echo "Installing Homebrew..."
    run /bin/bash -c 'set -o pipefail; curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh | /bin/bash'

    if [[ -x /opt/homebrew/bin/brew ]]; then
        BREW_BIN="/opt/homebrew/bin/brew"
    elif [[ -x /usr/local/bin/brew ]]; then
        BREW_BIN="/usr/local/bin/brew"
    elif (( DRY_RUN )); then
        if [[ "$(uname -m)" == "arm64" ]]; then
            BREW_BIN="/opt/homebrew/bin/brew"
        else
            BREW_BIN="/usr/local/bin/brew"
        fi
    else
        echo "Homebrew installation completed, but its brew executable was not found." >&2
        exit 1
    fi
fi

append_line_once() {
    local file="$1"
    local line="$2"

    if [[ -f "$file" ]] && grep -Fqx "$line" "$file"; then
        return
    fi

    if (( DRY_RUN )); then
        printf 'DRY RUN: would append to %s: %s\n' "$file" "$line"
    else
        printf '\n%s\n' "$line" >> "$file"
    fi
}

BREW_SHELLENV_LINE="eval \"\$(${BREW_BIN} shellenv)\""
for shell_profile in "$HOME/.zprofile" "$HOME/.bash_profile"; do
    append_line_once "$shell_profile" "$BREW_SHELLENV_LINE"
done
if (( DRY_RUN )); then
    echo "DRY RUN: would evaluate $BREW_BIN shellenv"
else
    eval "$("$BREW_BIN" shellenv)"
fi

echo "Updating Homebrew..."
run brew update

# These GNU utilities keep their g-prefixed names; macOS defaults are unchanged.
FORMULAE=(
    coreutils
    gnu-sed
    gnu-tar
    gnu-indent
    gnu-which
    grep
    findutils
    bash
    git
    nvm
    wget
    tmux
)
echo "Installing command-line packages..."
run brew install "${FORMULAE[@]}"

echo "Cleaning up..."
run brew cleanup

echo "Installing cask apps..."
# Mirrors the casks currently installed on this Mac.
CASKS=(
    adobe-acrobat-reader
    brave-browser
    canva
    daisydisk
    discord
    google-drive
    hermes-desktop
    ibkr
    itsycal
    jellyfin-media-player
    ledger-wallet
    microsoft-auto-update
    microsoft-edge
    microsoft-teams
    mkvtoolnix-app
    nextcloud
    numi
    obsidian
    philips-hue-sync
    plex
    slack
    telegram
    tradingview
    transmission
    the-unarchiver
    visual-studio-code
    vlc
    vorssaint
    warp
    wealthfolio
    whatsapp
    zoom
)
run brew install --cask "${CASKS[@]}"

run mkdir -p "$HOME/.nvm"
NVM_INIT_LINE='[ -s "$(brew --prefix nvm)/nvm.sh" ] && \. "$(brew --prefix nvm)/nvm.sh"'
VSCODE_PATH_LINE='export PATH="$PATH:/Applications/Visual Studio Code.app/Contents/Resources/app/bin"'
for shell_rc in "$HOME/.zshrc" "$HOME/.bash_profile"; do
    append_line_once "$shell_rc" 'export NVM_DIR="$HOME/.nvm"'
    append_line_once "$shell_rc" "$NVM_INIT_LINE"
    append_line_once "$shell_rc" "$VSCODE_PATH_LINE"
done

export NVM_DIR="$HOME/.nvm"
if (( DRY_RUN )); then
    run nvm install --lts
    run nvm alias default 'lts/*'
else
    # Load nvm now so this run can install a default Node.js LTS version.
    NVM_SCRIPT="$(brew --prefix nvm)/nvm.sh"
    source "$NVM_SCRIPT"
    nvm install --lts
    nvm alias default 'lts/*'
fi

if (( DRY_RUN )); then
    echo "Dry run completed; no changes were made."
else
    echo "Your macOS setup is completed!"
fi
