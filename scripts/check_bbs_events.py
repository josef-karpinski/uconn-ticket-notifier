#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from typing import Any

import requests
from login import sign_in


DEFAULT_URL = "https://uconnhuskies.evenue.net/students/events/BBS"
DEFAULT_REFERER = "https://uconnhuskies.evenue.net/signin?uf=ST&continue=%2Fstudents%2Fevents%2FBBS"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/145.0.0.0 Safari/537.36"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check the signed-in UConn BBS page for event counts.")
    parser.add_argument("--email", required=True, help="Login email.")
    parser.add_argument("--password", required=True, help="Login password.")
    parser.add_argument("--url", default=DEFAULT_URL, help="Target BBS events list URL.")
    parser.add_argument("--referer", default=DEFAULT_REFERER, help="Referer header to send.")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="Browser user-agent string.")
    parser.add_argument("--list", action="store_true", help="Print all parsed events.")
    parser.add_argument("--list-open", action="store_true", help="Print only open-now events.")
    parser.add_argument("--json", action="store_true", help="Print compact JSON instead of plain text.")
    return parser.parse_args()


def build_headers(cookie_header: str, user_agent: str, referer: str) -> dict[str, str]:
    return {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Cookie": cookie_header,
        "Pragma": "no-cache",
        "Referer": referer,
        "Upgrade-Insecure-Requests": "1",
        "User-Agent": user_agent,
        "sec-ch-ua": '"Not:A-Brand";v="99", "Google Chrome";v="145", "Chromium";v="145"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-User": "?1",
    }


def load_next_data(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise RuntimeError("Could not find __NEXT_DATA__ in response.")
    return json.loads(match.group(1))


def iter_event_like_lists(value: Any, path: str = "root") -> list[tuple[str, list[dict[str, Any]]]]:
    matches: list[tuple[str, list[dict[str, Any]]]] = []

    if isinstance(value, list):
        dict_items = [item for item in value if isinstance(item, dict)]
        if dict_items:
            event_like_count = 0
            for item in dict_items:
                keys = set(item.keys())
                if {"ITEMCD", "SEASONCD"} & keys or {"ITEMNAME", "EVENTNAME", "SSEVENTNAME"} & keys:
                    event_like_count += 1
            if event_like_count:
                matches.append((path, dict_items))
        for index, item in enumerate(value):
            matches.extend(iter_event_like_lists(item, f"{path}[{index}]"))
        return matches

    if isinstance(value, dict):
        for key, item in value.items():
            matches.extend(iter_event_like_lists(item, f"{path}.{key}"))

    return matches


def normalize_event(record: dict[str, Any], source_path: str, now: datetime) -> dict[str, Any] | None:
    item_code = record.get("ITEMCD")
    season_code = record.get("SEASONCD")
    display_name = record.get("SSEVENTNAME") or record.get("TITLE") or record.get("ITEMNAME") or record.get("EVENTNAME")
    if not display_name:
        return None

    event_id = f"{season_code}/{item_code}" if season_code and item_code else display_name
    sale_from = parse_utc(record.get("SALEFROMDT"))
    sale_to = parse_utc(record.get("SALETODT"))
    sold_out = bool(record.get("SOLD_OUT"))
    open_now = bool(sale_from and sale_to and sale_from <= now <= sale_to and not sold_out)

    return {
        "eventId": event_id,
        "displayName": display_name,
        "eventDate": record.get("EVENTDT"),
        "saleFrom": record.get("SALEFROMDT"),
        "saleTo": record.get("SALETODT"),
        "openNow": open_now,
    }


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def extract_events(html: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = load_next_data(html)
    page_props = (((data.get("props") or {}).get("pageProps")) or {})
    component_props = ((page_props.get("component") or {}).get("props") or {})
    ssr_data = component_props.get("ssrData")
    if not isinstance(ssr_data, dict):
        raise RuntimeError("No event list SSR data found.")

    candidates = iter_event_like_lists(ssr_data, "ssrData")
    if not candidates:
        raise RuntimeError("No event-like records found in SSR data.")

    now = datetime.now(timezone.utc)
    deduped: dict[str, dict[str, Any]] = {}
    for source_path, records in candidates:
        for record in records:
            normalized = normalize_event(record, source_path, now)
            if normalized:
                deduped[normalized["eventId"]] = normalized

    events = sorted(deduped.values(), key=lambda event: (event["eventDate"] or "", event["eventId"]))
    meta = {
        "context": page_props.get("context"),
        "signedIn": page_props.get("signedIn"),
        "sourcePaths": sorted({path for path, _ in candidates}),
    }
    return events, meta


def fetch_html(url: str, cookie_header: str, user_agent: str, referer: str) -> str:
    response = requests.get(
        url,
        headers=build_headers(cookie_header, user_agent, referer),
        timeout=30,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def print_plain(events: list[dict[str, Any]], list_events: bool, list_open: bool) -> None:
    open_events = [event for event in events if event["openNow"]]
    print(len(events))
    print(len(open_events))

    if list_open:
        for event in open_events:
            print(f"{event['eventId']}\t{event['displayName']}")
        return

    if list_events:
        for event in events:
            print(f"{event['eventId']}\t{event['displayName']}")


def main() -> int:
    args = parse_args()
    login_result = sign_in(args.email, args.password, user_agent=args.user_agent)
    pac_authz = login_result.get("pac-authz")
    if not pac_authz:
        raise RuntimeError(f"Sign-in did not return pac-authz: {json.dumps(login_result.get('json'), indent=2)}")
    cookie_header = f"pac-authz={pac_authz}"
    html = fetch_html(args.url, cookie_header, args.user_agent, args.referer)
    events, meta = extract_events(html)
    open_events = [event for event in events if event["openNow"]]

    if args.json:
        print(
            json.dumps(
                {
                    "event_count": len(events),
                    "open_event_count": len(open_events),
                    "event_ids": [event["eventId"] for event in events],
                    "open_event_ids": [event["eventId"] for event in open_events],
                    "events": events,
                    "meta": meta,
                },
                indent=2,
            )
        )
    else:
        print_plain(events, args.list, args.list_open)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
