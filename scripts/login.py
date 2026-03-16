#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from typing import Any

import requests


DEFAULT_DOMAIN = "https://uconnhuskies.evenue.net"
DEFAULT_SITE_ID = "ev_uconn"
DEFAULT_SIGNIN_URL = f"{DEFAULT_DOMAIN}/pac-api/auth/signin"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/145.0.0.0 Safari/537.36"
)


def build_signin_payload(email: str, password: str, site_id: str, domain: str) -> dict[str, object]:
    return {
        "email": email,
        "siteId": site_id,
        "domain": domain,
        "remember": False,
        "skipSession": False,
        "skipPac8": False,
        "isMobileSdk": False,
        "password": password,
    }


def build_signin_headers(user_agent: str, referer: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "Content-Type": "application/json",
        "Origin": DEFAULT_DOMAIN,
        "Pragma": "no-cache",
        "Referer": referer,
        "token-type": "",
        "User-Agent": user_agent,
        "sec-ch-ua": '"Not:A-Brand";v="99", "Google Chrome";v="145", "Chromium";v="145"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }


def sign_in(
    email: str,
    password: str,
    *,
    domain: str = DEFAULT_DOMAIN,
    site_id: str = DEFAULT_SITE_ID,
    signin_url: str = DEFAULT_SIGNIN_URL,
    user_agent: str = DEFAULT_USER_AGENT,
    referer: str = f"{DEFAULT_DOMAIN}/signin",
) -> dict[str, Any]:
    payload = build_signin_payload(email, password, site_id, domain)
    response = requests.post(
        signin_url,
        headers=build_signin_headers(user_agent, referer),
        data=json.dumps(payload),
        timeout=30,
    )
    response.raise_for_status()
    return {
        "status_code": response.status_code,
        "pac-authz": response.headers.get("pac-authz"),
        "json": response.json() if response.content else None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Log in to UConn eVenue and print pac-authz.")
    parser.add_argument("--email", required=True, help="Account email.")
    parser.add_argument("--password", required=True, help="Account password.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of the raw token.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = sign_in(args.email, args.password)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        pac_authz = result.get("pac-authz")
        if pac_authz:
            print(pac_authz)
        else:
            print(json.dumps(result.get("json"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
