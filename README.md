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

## Add a Docker app to UniFi DNS and Nginx Proxy Manager

`docker/add-docker-app-route.py` interactively creates a local DNS record in
UniFi Network and a proxy host in Nginx Proxy Manager using an existing
Let's Encrypt certificate.

Run it with Python 3:

```bash
python3 docker/add-docker-app-route.py
```

The script loads `docker/.env` by default (the `.env` beside the script).
It also accepts `--env-file PATH` to use a different file. This repository's
`docker/.env` is tracked, so credentials in it can be exposed through source
control; rotate any credentials already stored there and avoid committing
secrets. For a new private file, copy `.env.example` to an ignored location
and pass that path with `--env-file`. Restrict private-file permissions:

```bash
cp .env.example "$HOME/.unifi-docker-app.env"
chmod 600 "$HOME/.unifi-docker-app.env"
python3 docker/add-docker-app-route.py --env-file "$HOME/.unifi-docker-app.env"
```

Existing shell environment variables take precedence over values from the
file. Any settings omitted from the file are requested interactively; API keys
and passwords use hidden prompts and are not saved.
Supported keys are `UNIFI_URL`, `UNIFI_API_KEY`, `UNIFI_SITE` or
`UNIFI_SITE_ID`, `UNIFI_CA_BUNDLE`, `NPM_URL`, `NPM_USERNAME`, `NPM_PASSWORD`,
and `NPM_CA_BUNDLE`.

The script asks for the app hostname, proxy's LAN IP, and backend address and
port. It lists existing
Let's Encrypt certificates that cover the hostname, checks for duplicate DNS
and proxy entries, and displays the changes for confirmation before applying
them. Use `--dry-run` to authenticate and validate the configuration without
creating records.

The UniFi console and Nginx Proxy Manager must be reachable from the Mac.
For UniFi, enter an HTTPS hostname covered by the certificate installed on the
console, rather than its IP address. That hostname must resolve to the
console's LAN IP from the Mac. A trusted Let's Encrypt certificate needs no
CA bundle path; leave that prompt blank. For a private CA, provide its CA
bundle path. Certificate verification remains enabled. UniFi uses its local
Network Integration API's DNS policies endpoint (Network 10.1+). The script
uses the selected site's API ID and creates an A or AAAA DNS policy pointing
to the proxy's LAN IP.

To test a UniFi API key without prompting for Nginx Proxy Manager details or
making changes, run:

```bash
python3 docker/add-docker-app-route.py --test-unifi
```

The test calls UniFi's read-only site-list and DNS-policy endpoints. It uses
the same API authentication as the setup flow but makes no changes. The key
must be created in UniFi Network under Settings > Control Plane >
Integrations. Site Manager API keys use a different API and won't authenticate
against the local console endpoint.

For a UniFi self-signed certificate, add
`--trust-unifi-self-signed`. The script retrieves the certificate without
sending credentials, displays its SHA-256 fingerprint, and requires you to
confirm it before using it for verified TLS connections in that run. Compare
the fingerprint with a trusted source, such as the console's certificate
details; typing the displayed value without independently verifying it does
not protect against a man-in-the-middle attack. Use the certificate's
hostname in the HTTPS URL so hostname validation can succeed.

```bash
python3 docker/add-docker-app-route.py --test-unifi --trust-unifi-self-signed
```
