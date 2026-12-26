#!/usr/bin/env python3
"""Add a local UniFi DNS record and Nginx Proxy Manager proxy host."""

from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
from getpass import getpass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPCookieProcessor, Request, build_opener


class SetupError(Exception):
    """An expected configuration or API error."""


DEFAULT_ENV_FILE = Path(__file__).resolve().with_name(".env")


class ApiResponseError(SetupError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class ApiClient:
    def __init__(
        self, base_url: str, ca_bundle: str = "", trusted_cert_pem: str | None = None
    ) -> None:
        parsed = urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise SetupError("Enter a valid http:// or https:// base URL.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise SetupError("The base URL must not contain credentials, query, or fragment.")
        self.base_url = base_url.rstrip("/")
        try:
            context = ssl.create_default_context(cafile=ca_bundle or None)
            if trusted_cert_pem:
                context.load_verify_locations(cadata=trusted_cert_pem)
        except (OSError, ssl.SSLError) as exc:
            raise SetupError(f"Could not initialize TLS trust settings: {exc}") from exc
        self.opener = build_opener(
            HTTPCookieProcessor(http.cookiejar.CookieJar()),
            # Keep certificate verification enabled; a private CA can be supplied.
            HTTPSHandler(context=context),
        )
        self.headers: dict[str, str] = {}

    def request(
        self, method: str, path: str, payload: Any = None
    ) -> Any:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json", **self.headers}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            f"{self.base_url}{path}", data=body, headers=headers, method=method
        )
        try:
            with self.opener.open(request, timeout=20) as response:
                content = response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            suffix = f": {detail[:500]}" if detail else ""
            raise ApiResponseError(
                exc.code, f"{method} {path} failed with HTTP {exc.code}{suffix}"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise SetupError(f"Could not reach {self.base_url}: {exc}") from exc
        if not content:
            return None
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise SetupError(f"{method} {path} returned invalid JSON.") from exc


class UniFiIntegrationClient:
    DNS_POLICIES_PAGE_SIZE = 25

    def __init__(
        self,
        base_url: str,
        api_key: str,
        ca_bundle: str = "",
        trusted_cert_pem: str | None = None,
    ) -> None:
        self.api = ApiClient(base_url, ca_bundle, trusted_cert_pem)
        self.api.headers["X-API-KEY"] = api_key

    def sites(self) -> list[dict[str, Any]]:
        result = self.api.request("GET", "/proxy/network/integration/v1/sites")
        return api_data_list(result, "UniFi sites")

    def dns_policies(self, site_id: str) -> list[dict[str, Any]]:
        policies: list[dict[str, Any]] = []
        offset = 0
        while True:
            result = self.api.request(
                "GET",
                f"/proxy/network/integration/v1/sites/{site_id}/dns/policies"
                f"?offset={offset}&limit={self.DNS_POLICIES_PAGE_SIZE}",
            )
            page = api_data_list(result, "UniFi DNS policies")
            policies.extend(page)
            if len(page) < self.DNS_POLICIES_PAGE_SIZE:
                return policies
            offset += self.DNS_POLICIES_PAGE_SIZE

    def add_dns_policy(self, site_id: str, hostname: str, address: str) -> None:
        address_obj = ipaddress.ip_address(address)
        if address_obj.version == 4:
            record_type = "A_RECORD"
            address_field = "ipv4Address"
        else:
            record_type = "AAAA_RECORD"
            address_field = "ipv6Address"
        self.api.request(
            "POST",
            f"/proxy/network/integration/v1/sites/{site_id}/dns/policies",
            {
                "type": record_type,
                "enabled": True,
                "domain": hostname,
                address_field: str(address_obj),
                "ttlSeconds": 300,
            },
        )


class NginxProxyManagerClient:
    def __init__(self, base_url: str, ca_bundle: str = "") -> None:
        self.api = ApiClient(base_url, ca_bundle)

    def login(self, username: str, password: str) -> None:
        result = self.api.request(
            "POST", "/api/tokens", {"identity": username, "secret": password}
        )
        if not isinstance(result, dict) or not result.get("token"):
            raise SetupError("Nginx Proxy Manager did not return an API token.")
        self.api.headers["Authorization"] = f"Bearer {result['token']}"

    def certificates(self) -> list[dict[str, Any]]:
        return api_data_list(
            self.api.request("GET", "/api/nginx/certificates"),
            "Nginx Proxy Manager certificates",
        )

    def proxy_hosts(self) -> list[dict[str, Any]]:
        return api_data_list(
            self.api.request("GET", "/api/nginx/proxy-hosts"),
            "Nginx Proxy Manager proxy hosts",
        )

    def add_proxy_host(
        self,
        hostname: str,
        forward_scheme: str,
        forward_host: str,
        forward_port: int,
        certificate_id: int,
    ) -> None:
        self.api.request(
            "POST",
            "/api/nginx/proxy-hosts",
            {
                "domain_names": [hostname],
                "forward_scheme": forward_scheme,
                "forward_host": forward_host,
                "forward_port": forward_port,
                "certificate_id": certificate_id,
                "ssl_forced": True,
                "http2_support": True,
                "block_exploits": True,
                "allow_websocket_upgrade": True,
                "access_list_id": 0,
                "caching_enabled": False,
                "advanced_config": "",
                "locations": [],
                "meta": {},
                "hsts_enabled": False,
                "hsts_subdomains": False,
            },
        )


def api_data_list(result: Any, label: str) -> list[dict[str, Any]]:
    if isinstance(result, dict) and isinstance(result.get("data"), list):
        result = result["data"]
    if not isinstance(result, list) or any(not isinstance(item, dict) for item in result):
        raise SetupError(f"Unexpected response while listing {label}.")
    return result


def prompt(label: str, default: str | None = None) -> str:
    hint = f" [{default}]" if default else ""
    value = input(f"{label}{hint}: ").strip()
    value = value or (default or "")
    if not value:
        raise SetupError(f"{label} is required.")
    return value


def load_env_file(path_arg: str | None) -> dict[str, str]:
    path = Path(path_arg).expanduser() if path_arg else DEFAULT_ENV_FILE
    if not path.exists():
        if path_arg:
            raise SetupError(f"Env file does not exist: {path}")
        return {}
    if not path.is_file():
        raise SetupError(f"Env file is not a regular file: {path}")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SetupError(f"Could not read env file {path}: {exc}") from exc

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        name, separator, raw_value = line.partition("=")
        name = name.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise SetupError(f"Invalid env-file syntax at {path}:{line_number}.")

        raw_value = raw_value.strip()
        if raw_value.startswith(("'", '"')):
            quote = raw_value[0]
            closing_quote = raw_value.find(quote, 1)
            trailing = raw_value[closing_quote + 1 :].strip() if closing_quote >= 0 else ""
            if closing_quote < 0 or (trailing and not trailing.startswith("#")):
                raise SetupError(f"Invalid quoted value at {path}:{line_number}.")
            value = raw_value[1:closing_quote]
        else:
            value = re.split(r"\s+#", raw_value, maxsplit=1)[0].strip()
        values[name] = value
    return values


def configured_value(name: str, env_values: dict[str, str]) -> str | None:
    value = os.environ.get(name) or env_values.get(name)
    return value if value else None


def configured_prompt(
    label: str,
    name: str,
    env_values: dict[str, str],
    default: str | None = None,
) -> str:
    value = configured_value(name, env_values)
    return value if value is not None else prompt(label, default)


def configured_secret(label: str, name: str, env_values: dict[str, str]) -> str:
    value = configured_value(name, env_values)
    return value if value is not None else getpass(f"{label}: ")


def configured_path(name: str, env_values: dict[str, str]) -> str:
    return configured_value(name, env_values) or ""


def validate_hostname(hostname: str) -> str:
    hostname = hostname.rstrip(".").lower()
    if len(hostname) > 253 or "." not in hostname:
        raise SetupError("Enter the full app hostname, such as app.example.com.")
    labels = hostname.split(".")
    if any(
        not label
        or len(label) > 63
        or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
        for label in labels
    ):
        raise SetupError(f"Invalid hostname: {hostname}")
    return hostname


def trust_self_signed_certificate(base_url: str) -> str:
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise SetupError("Self-signed certificate trust requires an HTTPS URL.")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise SetupError("The UniFi URL contains an invalid port.") from exc

    try:
        with socket.create_connection((parsed.hostname, port), timeout=10) as connection:
            probe_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            probe_context.check_hostname = False
            probe_context.verify_mode = ssl.CERT_NONE
            with probe_context.wrap_socket(
                connection, server_hostname=parsed.hostname
            ) as tls_connection:
                certificate_der = tls_connection.getpeercert(binary_form=True)
    except (OSError, ssl.SSLError) as exc:
        raise SetupError(f"Could not retrieve the UniFi TLS certificate: {exc}") from exc
    if not certificate_der:
        raise SetupError("UniFi did not present a TLS certificate.")

    fingerprint = hashlib.sha256(certificate_der).hexdigest().upper()
    display_fingerprint = ":".join(
        fingerprint[index : index + 2] for index in range(0, len(fingerprint), 2)
    )
    print(
        "\nUniFi certificate SHA-256 fingerprint:\n"
        f"  {display_fingerprint}\n"
        "Verify this fingerprint using a trusted source, such as the UniFi "
        "console's certificate details, before continuing."
    )
    confirmation = input("Type the fingerprint exactly to trust it for this run: ")
    normalized_confirmation = confirmation.replace(":", "").replace(" ", "").upper()
    if normalized_confirmation != fingerprint:
        raise SetupError("Certificate fingerprint was not confirmed; stopping.")
    return ssl.DER_cert_to_PEM_cert(certificate_der)


def confirm_insecure_http(url: str, label: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "http":
        return
    host = parsed.hostname or ""
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host.lower() == "localhost"
    if not loopback:
        print(f"Warning: {label} uses HTTP; credentials will be sent without TLS.")
        if input("Continue anyway? [y/N]: ").strip().lower() not in ("y", "yes"):
            raise SetupError("Stopped because the connection is not encrypted.")


def certificate_covers(certificate: dict[str, Any], hostname: str) -> bool:
    names = certificate.get("domain_names", [])
    if isinstance(names, str):
        names = [names]
    for name in names:
        candidate = str(name).strip().lower().rstrip(".")
        if candidate == hostname:
            return True
        if candidate.startswith("*.") and hostname.endswith(candidate[1:]):
            leftmost_label = hostname[: -len(candidate[1:])].rstrip(".")
            if leftmost_label and "." not in leftmost_label:
                return True
    return False


def choose_certificate(
    certificates: list[dict[str, Any]], hostname: str
) -> dict[str, Any]:
    matches = [
        cert
        for cert in certificates
        if str(cert.get("provider", "")).lower() == "letsencrypt"
        and certificate_covers(cert, hostname)
    ]
    if not matches:
        raise SetupError(
            f"No existing Let's Encrypt certificate in Nginx Proxy Manager "
            f"covers {hostname}."
        )
    print("\nMatching Let's Encrypt certificates:")
    for index, cert in enumerate(matches, start=1):
        domains = cert.get("domain_names", [])
        if isinstance(domains, str):
            domains = [domains]
        print(f"  {index}. {cert.get('nice_name') or ', '.join(domains)} (ID {cert.get('id')})")
    selection = prompt("Certificate number", "1")
    if not selection.isdecimal() or not 1 <= int(selection) <= len(matches):
        raise SetupError("Choose one of the listed certificate numbers.")
    return matches[int(selection) - 1]


def hostname_is_present(hosts: list[dict[str, Any]], hostname: str) -> bool:
    for host in hosts:
        domains = host.get("domain_names", [])
        if isinstance(domains, str):
            domains = [domains]
        if hostname in {str(domain).lower().rstrip(".") for domain in domains}:
            return True
    return False


def choose_unifi_site(
    sites: list[dict[str, Any]], selection: str | None = None
) -> dict[str, Any]:
    if not sites:
        raise SetupError("The API key has access to no UniFi sites.")
    print("\nAccessible UniFi sites:")
    for site in sites:
        print(
            f"  {site.get('name', '(unnamed)')} "
            f"(reference: {site.get('internalReference', 'unknown')}, "
            f"ID: {site.get('id', 'unknown')})"
        )
    selection = (selection or prompt("Site name, internal reference, or ID", "Default")).casefold()
    matches = [
        site
        for site in sites
        if selection
        in {
            str(site.get("id", "")).casefold(),
            str(site.get("name", "")).casefold(),
            str(site.get("internalReference", "")).casefold(),
        }
    ]
    if len(matches) != 1:
        raise SetupError(f"Could not uniquely match UniFi site {selection!r}.")
    if not matches[0].get("id"):
        raise SetupError("The selected UniFi site response did not include a site ID.")
    return matches[0]


def select_unifi_site(
    sites: list[dict[str, Any]], env_values: dict[str, str]
) -> dict[str, Any]:
    site_selection = configured_value("UNIFI_SITE_ID", env_values) or configured_value(
        "UNIFI_SITE", env_values
    )
    return choose_unifi_site(sites, site_selection)


def test_unifi_access(
    trust_self_signed: bool, env_values: dict[str, str]
) -> int:
    print("UniFi API-key access test (read-only)\n")
    unifi_url = configured_prompt(
        "UniFi HTTPS URL (use a hostname covered by its certificate, not its IP)",
        "UNIFI_URL",
        env_values,
    ).rstrip("/")
    unifi_ca = configured_path("UNIFI_CA_BUNDLE", env_values)
    unifi_cert = None
    if not unifi_ca and trust_self_signed:
        unifi_cert = trust_self_signed_certificate(unifi_url)
    unifi_api_key = configured_secret("UniFi API key", "UNIFI_API_KEY", env_values)

    unifi = UniFiIntegrationClient(
        unifi_url, unifi_api_key, unifi_ca, unifi_cert
    )
    print("\nTesting the API key and listing accessible sites...")
    try:
        sites = unifi.sites()
    except ApiResponseError as exc:
        if exc.status_code == 401:
            raise SetupError(
                "UniFi rejected the API key. This test requires a local Network "
                "Integration API key from Network > Settings > Control Plane > "
                "Integrations; a Site Manager API key will not authenticate here."
            ) from exc
        raise
    selected_site = select_unifi_site(sites, env_values)
    policies = unifi.dns_policies(str(selected_site["id"]))
    print(
        f"Success: API key accepted and read {len(policies)} DNS policy/policies "
        f"from {selected_site.get('name', 'the selected site')}. No changes were made."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Interactively add a UniFi local DNS record and Nginx Proxy Manager host."
    )
    parser.add_argument(
        "--test-unifi",
        action="store_true",
        help="Test UniFi API-key access and read DNS policies; no changes are made.",
    )
    parser.add_argument(
        "--trust-unifi-self-signed",
        action="store_true",
        help=(
            "Pin UniFi's presented certificate for this run after you verify "
            "and confirm its SHA-256 fingerprint."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Authenticate and validate both APIs, but do not make changes.",
    )
    parser.add_argument(
        "--env-file",
        help=f"Credentials file (default: {DEFAULT_ENV_FILE})",
    )
    args = parser.parse_args()
    env_values = load_env_file(args.env_file)

    if args.test_unifi:
        return test_unifi_access(args.trust_unifi_self_signed, env_values)

    print("Docker app DNS and proxy setup\n")
    hostname = validate_hostname(prompt("App hostname"))
    proxy_address = prompt("Internal IP address of the proxy")
    try:
        proxy_address = str(ipaddress.ip_address(proxy_address))
    except ValueError as exc:
        raise SetupError("The proxy address must be an IPv4 or IPv6 address.") from exc
    forward_scheme = prompt("Backend scheme (http/https)", "http").lower()
    if forward_scheme not in ("http", "https"):
        raise SetupError("Backend scheme must be http or https.")
    forward_host = prompt("Backend host/IP")
    forward_port_text = prompt("Backend port")
    if not forward_port_text.isdecimal() or not 1 <= int(forward_port_text) <= 65535:
        raise SetupError("Backend port must be between 1 and 65535.")
    forward_port = int(forward_port_text)

    unifi_url = configured_prompt(
        "UniFi HTTPS URL (use a hostname covered by its certificate, not its IP)",
        "UNIFI_URL",
        env_values,
    ).rstrip("/")
    confirm_insecure_http(unifi_url, "UniFi")
    unifi_ca = configured_path("UNIFI_CA_BUNDLE", env_values)
    unifi_cert = None
    if not unifi_ca and args.trust_unifi_self_signed:
        unifi_cert = trust_self_signed_certificate(unifi_url)
    unifi_api_key = configured_secret("UniFi API key", "UNIFI_API_KEY", env_values)

    npm_url = configured_prompt(
        "Nginx Proxy Manager URL", "NPM_URL", env_values, "http://127.0.0.1:81"
    ).rstrip("/")
    confirm_insecure_http(npm_url, "Nginx Proxy Manager")
    npm_ca = configured_path("NPM_CA_BUNDLE", env_values)
    npm_user = configured_prompt(
        "Nginx Proxy Manager username", "NPM_USERNAME", env_values
    )
    npm_password = configured_secret(
        "Nginx Proxy Manager password", "NPM_PASSWORD", env_values
    )

    unifi = UniFiIntegrationClient(
        unifi_url, unifi_api_key, unifi_ca, unifi_cert
    )
    npm = NginxProxyManagerClient(npm_url, npm_ca)
    print("\nConnecting to UniFi...")
    sites = unifi.sites()
    selected_site = select_unifi_site(sites, env_values)
    site_id = str(selected_site["id"])
    records = unifi.dns_policies(site_id)
    print("Connecting to Nginx Proxy Manager...")
    npm.login(npm_user, npm_password)
    certificates = npm.certificates()
    proxy_hosts = npm.proxy_hosts()

    if any(
        str(record.get("domain", "")).lower().rstrip(".") == hostname
        for record in records
    ):
        raise SetupError(f"UniFi already has a DNS record named {hostname}; no changes made.")
    if hostname_is_present(proxy_hosts, hostname):
        raise SetupError(
            f"Nginx Proxy Manager already has a proxy host for {hostname}; no changes made."
        )

    certificate = choose_certificate(certificates, hostname)
    certificate_id = certificate.get("id")
    if not isinstance(certificate_id, int):
        raise SetupError("The selected certificate has an invalid ID.")

    print("\nPlanned changes:")
    print(f"  UniFi site:         {selected_site.get('name', site_id)}")
    print(f"  Local DNS:          {hostname} -> {proxy_address}")
    print(f"  Proxy host:         https://{hostname}")
    print(f"  Backend:            {forward_scheme}://{forward_host}:{forward_port}")
    print(f"  Certificate:        {certificate.get('nice_name') or certificate_id} (ID {certificate_id})")
    print("  WebSocket support:  Yes")
    print("  Force SSL:          Yes")
    print("  HTTP/2 support:     Yes")
    if args.dry_run:
        print("\nDry run complete; no changes were made.")
        return 0

    if input("\nApply these changes? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("Cancelled; no changes were made.")
        return 0

    unifi.add_dns_policy(site_id, hostname, proxy_address)
    try:
        npm.add_proxy_host(
            hostname, forward_scheme, forward_host, forward_port, certificate_id
        )
    except SetupError as exc:
        raise SetupError(
            f"UniFi DNS record was created, but the Nginx Proxy Manager host failed: {exc}"
        ) from exc
    print("\nDNS record and proxy host created successfully.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SetupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        sys.exit(130)
