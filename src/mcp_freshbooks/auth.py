"""Only the local setup process can start OAuth. No callback web server."""
import getpass
import hmac
import json
import re
import secrets
import socket
import subprocess
import sys
import time
import warnings
from contextlib import ExitStack
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from . import vault

ORIGIN = "https://api.freshbooks.com"
AUTHORIZE = "https://auth.freshbooks.com/oauth/authorize/"
REDIRECT = "https://localhost:8555/callback"
SCOPES = frozenset(f"user:{s}:read" for s in (
    "profile", "clients", "invoices", "estimates", "expenses", "payments",
    "projects", "time_entries", "taxes", "billable_items", "reports",
))


class SetupRequired(Exception):
    pass


def callback(url, expected, deadline):
    if time.monotonic() > deadline or not expected or len(url) > 8192:
        raise SetupRequired
    if url.partition("?")[0] != REDIRECT or "#" in url or not url.isascii():
        raise SetupRequired
    query = parse_qs(urlsplit(url).query, keep_blank_values=True, max_num_fields=10)
    state = query.get("state", [])
    codes = query.get("code", [])
    if ("error" in query or len(state) != 1 or len(codes) != 1 or not codes[0]
            or not state[0].isascii() or not hmac.compare_digest(state[0], expected)):
        raise SetupRequired
    return codes[0]


def check_scopes(token):
    for key in ("scope", "scopes"):
        if key not in token:
            continue
        raw = token[key]
        scopes = raw.replace(",", " ").split() if isinstance(raw, str) else raw
        if not isinstance(scopes, list) or not scopes or not set(scopes) <= SCOPES:
            raise SetupRequired


def exchange(record, *, code=None):
    # The only POST in the application is to this fixed OAuth endpoint.
    body = {k: record[k] for k in ("client_id", "client_secret")}
    body["redirect_uri"] = REDIRECT
    if code is None:
        body.update(grant_type="refresh_token", refresh_token=record["refresh_token"])
    else:
        body.update(grant_type="authorization_code", code=code)
    with httpx.Client(trust_env=False, timeout=15, follow_redirects=False) as client:
        response = client.post(ORIGIN + "/auth/oauth/token", json=body)
        response.raise_for_status()
        token = response.json()
    check_scopes(token)
    if not all(isinstance(token.get(k), str) and token[k] for k in ("access_token", "refresh_token")):
        raise SetupRequired
    lifetime = min(43200, int(token["expires_in"]))
    if lifetime < 60:
        raise SetupRequired
    return dict(record, access_token=token["access_token"], refresh_token=token["refresh_token"],
                expires_at=time.time() + lifetime)


def session():
    with vault.exclusive():
        record = vault.load()
        if not record or not record.get("business"):
            raise SetupRequired
        if time.time() + 60 >= record["expires_at"]:
            record = exchange(record)
            vault.save(record)
        return record


def businesses(data):
    result = []
    for member in data["response"]["business_memberships"]:
        biz = member.get("business") or {}
        if not (re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(biz.get("account_id") or ""))
                and re.fullmatch(r"[1-9][0-9]{0,18}", str(biz.get("id") or ""))):
            continue
        result.append({k: biz.get(k) for k in ("account_id", "id", "business_uuid", "name")})
    return result


def _setup():
    if not sys.stdin.isatty():
        raise SetupRequired
    warnings.simplefilter("error", getpass.GetPassWarning)
    print("FreshBooks • local read-only setup. Paste each value here and press Return.")
    print("Input is hidden. Never paste credentials into an AI chat.")
    client_id = getpass.getpass("Client ID: ").strip()
    secret = getpass.getpass("Client secret: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9._~-]{10,256}", client_id) or len(secret) < 10:
        raise SetupRequired
    state = secrets.token_urlsafe(32)
    url = AUTHORIZE + "?" + urlencode(dict(client_id=client_id, response_type="code",
                                          redirect_uri=REDIRECT, state=state))
    with ExitStack() as stack:
        # Reserve both loopback addresses without listening. A connection error
        # is intentional. No TLS exception or persistent local CA is needed.
        for family, host in ((socket.AF_INET6, "::1"), (socket.AF_INET, "127.0.0.1")):
            sock = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((host, 8555))
        print("Check the app name and approve only read permissions in the browser.")
        print("The localhost connection error is expected. Copy the full address from the")
        print("address bar and paste it here within five minutes. Do not bypass TLS warnings.")
        deadline = time.monotonic() + 300
        subprocess.run(["/usr/bin/open", url], check=True)
        code = callback(getpass.getpass("Local redirect URL: ").strip(), state, deadline)
    record = exchange(dict(client_id=client_id, client_secret=secret), code=code)
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=15) as client:
        response = client.get(ORIGIN + "/auth/api/v1/users/me",
                              headers={"Authorization": "Bearer " + record["access_token"]})
        response.raise_for_status()
        choices = businesses(response.json())
    if not choices:
        raise SetupRequired
    for i, biz in enumerate(choices, 1):
        print(i, json.dumps(biz["name"]), "business", biz["id"])
    index = int(input("Choose the business number to link: "))
    if not 1 <= index <= len(choices):
        raise SetupRequired
    record["business"] = choices[index - 1]
    with vault.exclusive():
        vault.save(record)
        if vault.load() != record:
            raise vault.VaultError
    print("Connected. Credentials are in macOS Keychain. Run freshbooks_whoami in Codex.")


def connect():
    try:
        _setup()
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Setup failed or cancelled. Check app, read scopes, callback and Keychain, then retry.") from None
