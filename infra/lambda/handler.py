from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any
from urllib import error, request

import boto3


DEFAULT_DOMAIN = "https://uconnhuskies.evenue.net"
DEFAULT_SIGNIN_URL = f"{DEFAULT_DOMAIN}/pac-api/auth/signin"
DEFAULT_BBS_URL = f"{DEFAULT_DOMAIN}/students/events/BBS"
DEFAULT_BBS_REFERER = f"{DEFAULT_DOMAIN}/signin?uf=ST&continue=%2Fstudents%2Fevents%2FBBS"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/145.0.0.0 Safari/537.36"
)


ssm_client = boto3.client("ssm")
ses_client = boto3.client("ses")


class AuthError(RuntimeError):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso8601(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def load_json_parameter(name: str, *, with_decryption: bool, default: dict[str, Any]) -> dict[str, Any]:
    try:
        response = ssm_client.get_parameter(Name=name, WithDecryption=with_decryption)
    except ssm_client.exceptions.ParameterNotFound:
        return dict(default)
    return json.loads(response["Parameter"]["Value"])


def save_json_parameter(name: str, value: dict[str, Any], *, secure: bool) -> None:
    ssm_client.put_parameter(
        Name=name,
        Value=json.dumps(value),
        Type="SecureString" if secure else "String",
        Overwrite=True,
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


def build_bbs_headers(token: str, user_agent: str, referer: str) -> dict[str, str]:
    return {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Cookie": f"pac-authz={token}",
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


def http_json_post(url: str, headers: dict[str, str], payload: dict[str, object]) -> tuple[dict[str, str], dict[str, Any] | None]:
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(url, data=data, headers=headers, method="POST")
    try:
        with request.urlopen(req, timeout=30) as response:
            body = response.read().decode("utf-8")
            parsed = json.loads(body) if body else None
            return dict(response.headers.items()), parsed
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise AuthError(f"signin failed with HTTP {exc.code}: {body[:500]}") from exc


def http_get_text(url: str, headers: dict[str, str]) -> str:
    req = request.Request(url, headers=headers, method="GET")
    try:
        with request.urlopen(req, timeout=30) as response:
            return response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"page fetch failed with HTTP {exc.code}: {body[:500]}") from exc


def sign_in(config: dict[str, Any], user_agent: str) -> str:
    payload = build_signin_payload(
        config["login_email"],
        config["login_password"],
        config.get("site_id", "ev_uconn"),
        DEFAULT_DOMAIN,
    )
    headers, body = http_json_post(
        DEFAULT_SIGNIN_URL,
        build_signin_headers(user_agent, f"{DEFAULT_DOMAIN}/signin"),
        payload,
    )
    token = headers.get("pac-authz")
    if token:
        return token
    raise AuthError(f"signin succeeded without pac-authz header: {json.dumps(body)}")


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


def normalize_event(record: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    item_code = record.get("ITEMCD")
    season_code = record.get("SEASONCD")
    display_name = record.get("SSEVENTNAME") or record.get("TITLE") or record.get("ITEMNAME") or record.get("EVENTNAME")
    if not display_name:
        return None

    event_id = f"{season_code}/{item_code}" if season_code and item_code else display_name
    sale_from = parse_iso8601(record.get("SALEFROMDT"))
    sale_to = parse_iso8601(record.get("SALETODT"))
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


def fetch_event_summary(token: str, bbs_url: str, referer: str, user_agent: str) -> dict[str, Any]:
    html = http_get_text(bbs_url, build_bbs_headers(token, user_agent, referer))
    next_data = load_next_data(html)
    page_props = (((next_data.get("props") or {}).get("pageProps")) or {})
    if not page_props.get("signedIn"):
        raise AuthError("BBS page returned an unauthenticated response.")

    component_props = ((page_props.get("component") or {}).get("props") or {})
    ssr_data = component_props.get("ssrData")
    if not isinstance(ssr_data, dict):
        raise RuntimeError("No event list SSR data found.")

    candidates = iter_event_like_lists(ssr_data, "ssrData")
    now = utc_now()
    deduped: dict[str, dict[str, Any]] = {}
    for _, records in candidates:
        for record in records:
            normalized = normalize_event(record, now)
            if normalized:
                deduped[normalized["eventId"]] = normalized

    events = sorted(deduped.values(), key=lambda event: (event["eventDate"] or "", event["eventId"]))
    open_events = [event for event in events if event["openNow"]]
    return {
        "event_count": len(events),
        "open_event_count": len(open_events),
        "event_ids": [event["eventId"] for event in events],
        "open_event_ids": [event["eventId"] for event in open_events],
        "events": events,
    }


def should_refresh_token(state: dict[str, Any], refresh_after_seconds: int) -> bool:
    token = state.get("pac_authz")
    refreshed_at = parse_iso8601(state.get("refreshed_at"))
    if not token or not refreshed_at:
        return True
    return utc_now() - refreshed_at >= timedelta(seconds=refresh_after_seconds)


def send_email(
    subject: str,
    text_body: str,
    source_email: str,
    target_email: str,
    *,
    html_body: str | None = None,
) -> None:
    body: dict[str, Any] = {
        "Text": {"Data": text_body, "Charset": "UTF-8"},
    }
    if html_body:
        body["Html"] = {"Data": html_body, "Charset": "UTF-8"}

    ses_client.send_email(
        Source=source_email,
        Destination={"ToAddresses": [target_email]},
        Message={
            "Subject": {"Data": subject, "Charset": "UTF-8"},
            "Body": body,
        },
    )


def format_summary_text(summary: dict[str, Any], previous_total: int | None, previous_open: int | None) -> str:
    lines = [
        f"Total events: {previous_total} -> {summary['event_count']}" if previous_total is not None else f"Total events: {summary['event_count']}",
        f"Open events: {previous_open} -> {summary['open_event_count']}" if previous_open is not None else f"Open events: {summary['open_event_count']}",
        "",
        "Events:",
    ]
    for event in summary["events"]:
        marker = "ACTIVE" if event["openNow"] else "inactive"
        lines.append(f"- {event['eventId']} | {event['displayName']} | {marker}")
    return "\n".join(lines)


def format_summary_html(summary: dict[str, Any], previous_total: int | None, previous_open: int | None) -> str:
    parts = [
        "<html><body style='font-family:Arial,sans-serif;'>",
        "<h1>UConn Ticket Update</h1>",
        f"<p><strong>Total events:</strong> {escape(str(previous_total))} -&gt; {summary['event_count']}</p>" if previous_total is not None else f"<p><strong>Total events:</strong> {summary['event_count']}</p>",
        f"<p><strong>Open events:</strong> {escape(str(previous_open))} -&gt; {summary['open_event_count']}</p>" if previous_open is not None else f"<p><strong>Open events:</strong> {summary['open_event_count']}</p>",
        "<ul>",
    ]
    for event in summary["events"]:
        if event["openNow"]:
            label = "<strong style='font-size:20px;color:#b00020;'>ACTIVE NOW</strong>"
        else:
            label = "<span style='color:#555;'>inactive</span>"
        parts.append(
            "<li style='margin-bottom:12px;'>"
            f"{label}<br>"
            f"<strong>{escape(event['eventId'])}</strong><br>"
            f"{escape(event['displayName'])}<br>"
            f"<span style='color:#555;'>eventDate={escape(str(event.get('eventDate') or ''))}</span>"
            "</li>"
        )
    parts.append("</ul></body></html>")
    return "".join(parts)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context

    config_parameter_name = os.environ["CONFIG_PARAMETER_NAME"]
    state_parameter_name = os.environ["STATE_PARAMETER_NAME"]
    target_email = os.environ["NOTIFICATION_EMAIL"]
    source_email = os.environ["SES_SOURCE_EMAIL"]
    refresh_after_seconds = int(os.environ.get("TOKEN_REFRESH_AFTER_SECONDS", "3600"))
    bbs_url = os.environ.get("BBS_URL", DEFAULT_BBS_URL)
    bbs_referer = os.environ.get("BBS_REFERER", DEFAULT_BBS_REFERER)
    user_agent = os.environ.get("USER_AGENT", DEFAULT_USER_AGENT)

    config = load_json_parameter(config_parameter_name, with_decryption=True, default={})
    state = load_json_parameter(
        state_parameter_name,
        with_decryption=True,
        default={
            "pac_authz": "",
            "refreshed_at": "",
            "event_count": None,
            "open_event_count": None,
        },
    )

    try:
        if should_refresh_token(state, refresh_after_seconds):
            state["pac_authz"] = sign_in(config, user_agent)
            state["refreshed_at"] = utc_now().isoformat()

        try:
            summary = fetch_event_summary(state["pac_authz"], bbs_url, bbs_referer, user_agent)
        except AuthError:
            state["pac_authz"] = sign_in(config, user_agent)
            state["refreshed_at"] = utc_now().isoformat()
            summary = fetch_event_summary(state["pac_authz"], bbs_url, bbs_referer, user_agent)
    except AuthError as exc:
        send_email(
            subject="UConn ticket checker login failed",
            text_body=str(exc),
            source_email=source_email,
            target_email=target_email,
        )
        raise
    except Exception:
        raise

    previous_total = state.get("event_count")
    previous_open = state.get("open_event_count")

    state["event_count"] = summary["event_count"]
    state["open_event_count"] = summary["open_event_count"]
    save_json_parameter(state_parameter_name, state, secure=True)

    initial_run = previous_total is None and previous_open is None
    changed = False
    if previous_total is not None and previous_total != summary["event_count"]:
        changed = True
    if previous_open is not None and previous_open != summary["open_event_count"]:
        changed = True

    if initial_run or changed:
        subject = "UConn ticket baseline" if initial_run else "UConn ticket counts changed"
        text_body = format_summary_text(summary, previous_total, previous_open)
        html_body = format_summary_html(summary, previous_total, previous_open)
        send_email(
            subject=subject,
            text_body=text_body,
            source_email=source_email,
            target_email=target_email,
            html_body=html_body,
        )

    return {
        "event_count": summary["event_count"],
        "open_event_count": summary["open_event_count"],
        "event_ids": summary["event_ids"],
        "open_event_ids": summary["open_event_ids"],
        "token_refreshed_at": state["refreshed_at"],
        "notified": initial_run or changed,
    }
