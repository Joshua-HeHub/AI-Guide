#!/usr/bin/env python3
"""Verify a Redmine form session and optionally read one issue without changing it."""

import argparse
import html
import http.cookiejar
import json
import os
from pathlib import Path
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request


BASE = "https://192.0.2.2:8443"
CONFIG = Path("/bmc/joshua/.config/redmine")


class SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if (target.scheme, target.netloc) != ("https", "192.0.2.2:8443"):
            raise ValueError("Redmine redirected outside the approved origin; stopped.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", type=int)
    parser.add_argument("--output", type=Path, help="Save the issue HTML privately.")
    parser.add_argument("--allow-internal-self-signed", action="store_true")
    args = parser.parse_args()
    if args.issue is not None and args.issue <= 0:
        parser.error("--issue must be positive")
    if args.output and not args.issue:
        parser.error("--output requires --issue")

    credentials = CONFIG / "credentials"
    if credentials.stat().st_mode & 0o777 != 0o600:
        raise ValueError("Redmine credentials must have permissions 600.")
    values = {}
    for line in credentials.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    if not values.get("REDMINE_USER") or not values.get("REDMINE_PASS"):
        raise ValueError("Redmine username or password is missing.")
    if values.get("REDMINE_BASE", BASE).rstrip("/") != BASE:
        raise ValueError("Credential origin differs from the approved Redmine origin.")

    context = ssl.create_default_context()
    if args.allow_internal_self_signed:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    jar = http.cookiejar.MozillaCookieJar()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        SameOriginRedirect(),
        urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(jar),
    )

    def request(path, data=None):
        with opener.open(BASE + path, data=data, timeout=20) as response:
            return response.status, response.geturl(), response.read().decode("utf-8", "replace")

    _, _, login = request("/login")
    match = re.search(r'name="authenticity_token"[^>]*value="([^"]+)"', login)
    if not match:
        raise ValueError("Redmine login form has no CSRF token.")
    body = urllib.parse.urlencode({
        "authenticity_token": html.unescape(match.group(1)),
        "username": values["REDMINE_USER"],
        "password": values["REDMINE_PASS"],
        "login": "Login",
    }).encode()
    request("/login", body)
    status, url, account = request("/my/account")
    if urllib.parse.urlsplit(url).path != "/my/account" or not re.search(r'href=["\'][^"\']*/logout', account):
        raise ValueError("Redmine account readback did not confirm authentication.")
    cookie_path = CONFIG / "session.cookies"
    fd = os.open(cookie_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    os.close(fd)
    jar.save(str(cookie_path), ignore_discard=True, ignore_expires=True)
    result = {"account_http": status, "authenticated": True,
              "self_signed_compatibility": args.allow_internal_self_signed}
    if args.issue:
        status, url, issue = request(f"/issues/{args.issue}")
        if urllib.parse.urlsplit(url).path != f"/issues/{args.issue}" or 'class="subject"' not in issue:
            raise ValueError("Redmine issue readback did not confirm the requested issue.")
        if args.output:
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(issue)
        result.update(issue=args.issue, issue_http=status, issue_readable=True)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, urllib.error.URLError) as error:
        print(f"Redmine session verification failed: {error}", file=sys.stderr)
        sys.exit(1)
