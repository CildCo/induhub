#!/usr/bin/env python3
"""Report or delete test-generated data through the public API.

The default is a dry run. Only rows whose code or name starts with a known
test prefix are considered; demo data and the d10 live fixtures are kept
unless ``--include-fixtures`` is passed.

    INDUHUB_WEB_URL=http://127.0.0.1:8080 \
    INDUHUB_ADMIN_PASSWORD=admin123 python scripts/test_data_reset.py

    ... --apply
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any

BASE = os.environ.get("INDUHUB_WEB_URL", "http://127.0.0.1:8080").rstrip("/")
ADMIN = os.environ.get("INDUHUB_ADMIN_USER", "admin")
PASSWORD = os.environ.get("INDUHUB_ADMIN_PASSWORD", "admin123")

PREFIX = re.compile(r"^(E2E[- _]|e2e_|quota-|notify-)")
PROTECTED = {
    "e2e_operator",
    "e2e_viewer",
    "e2e_site_operator",
    "e2e_siteop",
    "e2e_platform",
    # d10/d12 live fixtures; their suites reuse or recreate them.
    "E2E-SITE-A-DEV",
    "E2E-SITE-B-DEV",
    "E2E-ACCEPT-P",
    "E2E 验收产品",
    "E2E-FLOW-D",
}


def call(method: str, path: str, token: str | None = None, body: Any = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = None
        return error.code, payload
    except (TimeoutError, urllib.error.URLError, ConnectionError):
        return None, None


def login() -> str:
    status, data = call(
        "POST", "/api/v1/auth/login", body={"username": ADMIN, "password": PASSWORD}
    )
    if status != 200 or not isinstance(data, dict):
        raise SystemExit(f"admin login failed with HTTP {status}")
    return str(data["access_token"])


def fetch_all(path: str, token: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[Any] = set()
    page = 1
    while page <= 100:
        separator = "&" if "?" in path else "?"
        status, data = call("GET", f"{path}{separator}page={page}&page_size=100", token)
        if status != 200:
            raise SystemExit(f"GET {path} failed with HTTP {status}")
        if isinstance(data, list):
            return data
        items = data.get("items", []) if isinstance(data, dict) else []
        # Some list endpoints answer with every row regardless of pagination.
        fresh = [item for item in items if item.get("id") not in seen]
        if not fresh:
            break
        for item in fresh:
            seen.add(item.get("id"))
            rows.append(item)
        total = data.get("total") if isinstance(data, dict) else None
        if len(items) < 100 or (total is not None and len(rows) >= total):
            break
        page += 1
    return rows


def label(row: dict[str, Any]) -> str:
    return str(row.get("code") or row.get("name") or row.get("id"))


def matches(row: dict[str, Any], include_fixtures: bool) -> bool:
    code = str(row.get("code") or "")
    name = str(row.get("name") or "")
    if not include_fixtures and (code in PROTECTED or name in PROTECTED):
        return False
    return bool(PREFIX.match(code) or PREFIX.match(name))


def asset_depth(asset: dict[str, Any], by_id: dict[int, dict[str, Any]]) -> int:
    depth = 0
    parent = asset.get("parent_id")
    seen: set[int] = set()
    while parent and parent in by_id and parent not in seen:
        seen.add(parent)
        depth += 1
        parent = by_id[parent].get("parent_id")
    return depth


def collect(token: str, include_fixtures: bool):
    kinds = [
        ("dashboards", "/api/v1/dashboards"),
        ("rules", "/api/v1/rules"),
        ("channels", "/api/v1/notification-channels"),
        ("edge nodes", "/api/v1/edge/nodes"),
        ("device groups", "/api/v1/device-groups"),
        ("devices", "/api/v1/devices"),
        ("device packages", "/api/v1/device-packages"),
        ("assets", "/api/v1/assets"),
        ("driver instances", "/api/v1/driver-instances"),
        ("products", "/api/v1/products"),
        ("roles", "/api/v1/roles"),
    ]
    found: list[tuple[str, str, list[dict[str, Any]]]] = []
    for name, path in kinds:
        rows = [row for row in fetch_all(path, token) if matches(row, include_fixtures)]
        found.append((name, path, rows))
    return found


def ordered(kinds):
    order = [
        "dashboards",
        "rules",
        "channels",
        "edge nodes",
        "device groups",
        "devices",
        "device packages",
        "assets",
        "driver instances",
        "products",
        "roles",
    ]
    by_name = {name: (name, path, rows) for name, path, rows in kinds}
    result = [by_name[name] for name in order if name in by_name]
    for name, path, rows in result:
        if name == "assets":
            ids = {row["id"]: row for row in rows}
            rows.sort(key=lambda row: asset_depth(row, ids), reverse=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="delete the matched rows; without it only a report is printed",
    )
    parser.add_argument(
        "--include-fixtures",
        action="store_true",
        help="also match the d10 fixture roles and users",
    )
    args = parser.parse_args()

    token = login()
    kinds = ordered(collect(token, args.include_fixtures))

    total = 0
    deleted = 0
    failed = 0
    for name, path, rows in kinds:
        total += len(rows)
        print(f"{name}: {len(rows)}")
        for row in rows[:10]:
            print(f"  - {label(row)}")
        if len(rows) > 10:
            print(f"  … {len(rows) - 10} more")
        if not args.apply:
            continue
        for row in rows:
            status, payload = call("DELETE", f"{path}/{row['id']}", token)
            if status is None:
                # A slow cascade can outlive the socket timeout; retry once.
                status, payload = call("DELETE", f"{path}/{row['id']}", token)
            if status in (200, 204):
                deleted += 1
            else:
                failed += 1
                message = payload.get("message") if isinstance(payload, dict) else ""
                detail = f": {message}" if message else ""
                print(
                    f"  failed {label(row)} -> HTTP {status}{detail}",
                    file=sys.stderr,
                )

    print()
    if not args.apply:
        print(f"dry run: {total} rows matched; re-run with --apply to delete")
    else:
        print(f"deleted {deleted} rows, {failed} failed")
    print("sites and users have no delete endpoint; review them manually.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
