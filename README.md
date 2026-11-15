# macOS setup

This repository contains `macos-setup-script.sh`, a Bash script for installing
Homebrew command-line packages and applications on a new or freshly installed
Mac. It supports Apple Silicon and Intel Homebrew installations.

## Test without making changes

Run a dry run to print the commands and shell-profile edits the setup would
perform without installing software or changing files:

```bash
./macos-setup-script.sh --dry-run
```

The dry run may check whether Xcode Command Line Tools and Homebrew are
available, but it does not install them. On a new Mac, if the tools are
missing, the output shows the install command that would be run.

## Run setup

1. Review the package and cask lists in `macos-setup-script.sh`.
2. Make the script executable if needed:

   ```bash
   chmod +x macos-setup-script.sh
   ```

3. Run it:

   ```bash
   ./macos-setup-script.sh
   ```

The script requires macOS and the Xcode Command Line Tools. If those tools
aren't installed, it starts the macOS installer and exits; complete that
installation, then run the setup script again. Homebrew may also request
administrator authorization during installation.

The script installs the listed Homebrew formulae and casks, configures Homebrew
in the zsh and Bash profile files, configures nvm, and installs the Node.js LTS
release as the default. Re-running it is supported; it avoids adding duplicate
profile lines.

## Installed packages

### Homebrew formulae

- `coreutils`, `findutils`, `gnu-indent`, `gnu-sed`, `gnu-tar`, `gnu-which`,
  `grep`
- `bash`, `git`, `nvm`, `tmux`, `wget`

GNU utilities retain their `g`-prefixed executable names, and the script does
not replace the macOS defaults.

### Homebrew casks

- `adobe-acrobat-reader`, `brave-browser`, `canva`, `daisydisk`, `discord`,
  `google-drive`, `hermes-desktop`, `ibkr`, `itsycal`,
  `jellyfin-media-player`, `ledger-wallet`
- `microsoft-auto-update`, `microsoft-edge`, `microsoft-teams`,
  `mkvtoolnix-app`, `nextcloud`, `numi`, `obsidian`, `philips-hue-sync`,
  `plex`
- `slack`, `telegram`, `tradingview`, `transmission`, `the-unarchiver`,
  `visual-studio-code`, `vlc`, `vorssaint`, `warp`, `wealthfolio`, `whatsapp`,
  `zoom`

The cask list reflects the applications selected for this setup and can be
edited to suit another Mac.
