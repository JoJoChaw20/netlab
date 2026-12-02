#!/usr/bin/env python3
"""Plan and reconcile the lab VLAN and ACL collections."""

import argparse
import os
import random
import sys
import time
import uuid

import requests
from validate import MODULE, validate

VLANS = "/api/v1/vlans"
ACL = "/api/v1/acl/entries"


class Client:
    def __init__(self):
        self.url = os.environ.get("LAB_API_URL", "http://api:8000").rstrip("/")
        self.user = os.environ.get("LAB_USERNAME")
        self.password = os.environ.get("LAB_PASSWORD")
        if not self.user or not self.password:
            raise ValueError("Set LAB_USERNAME and LAB_PASSWORD in the environment.")
        self.token = None

    @staticmethod
    def check_response(response):
        if not response.ok:
            raise ValueError(f"HTTP {response.status_code}: {response.text}")

    def login(self):
        response = requests.post(
            self.url + "/api/v1/auth/token",
            json={"username": self.user, "password": self.password},
            timeout=5,
        )
        self.check_response(response)
        self.token = response.json()["token"]
        print(f"Logged in as {self.user}", flush=True)

    def request(self, method, path, body=None):
        # Each logical ACL creation keeps its key across retries and re-login.
        headers = {"Connection": "close"}
        if method == "POST":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        failures = 0
        refreshes = 0
        while True:
            if self.token is None:
                self.login()
            headers["Authorization"] = f"Bearer {self.token}"
            try:
                response = requests.request(
                    method, self.url + path, headers=headers, json=body, timeout=5
                )
            except (requests.ConnectionError, requests.Timeout):
                if failures == 7:
                    raise
                delay = min(2**failures, 8) + random.random() / 4
                print(f"Response lost, retrying {method} {path}", flush=True)
            else:
                if response.status_code == 401:
                    if refreshes == 8:
                        raise ValueError(f"Authentication retries exhausted for {method} {path}")
                    refreshes += 1
                    self.token = None
                    continue
                if response.status_code == 404 and method == "DELETE":
                    return None
                if response.status_code not in (429, 503) or failures == 7:
                    self.check_response(response)
                    return response.json() if response.content else None
                delay = int(response.headers.get("Retry-After", "1"))
                if response.status_code == 503:
                    delay = max(delay, min(2**failures, 8)) + random.random() / 4
                print(f"HTTP {response.status_code}, retrying {method} {path}", flush=True)
            failures += 1
            time.sleep(delay)


def acl_fields(entry):
    return {
        "action": entry["action"],
        "src": entry["src"],
        "dst": entry["dst"],
        "protocol": entry.get("protocol", "any"),
        "port": entry.get("port"),
        "description": entry.get("description", ""),
    }


def plan(client, intent):
    current_vlans = {vlan["id"]: vlan["name"] for vlan in client.request("GET", VLANS)["items"]}
    current_vlans.pop(1, None)
    desired_vlans = {vlan["id"]: vlan["name"] for vlan in intent["vlans"]}
    changes = []
    for vid, name in sorted(desired_vlans.items()):
        if current_vlans.get(vid) != name:
            changes.append(("PUT", f"{VLANS}/{vid}", {"name": name}))
    for vid in sorted(current_vlans.keys() - desired_vlans.keys()):
        changes.append(("DELETE", f"{VLANS}/{vid}", None))

    desired_acl = [acl_fields(entry) for entry in intent["acl"]]
    matched = 0
    # The API appends entries. Keep the longest matching desired prefix in order.
    for entry in client.request("GET", ACL)["items"]:
        if matched < len(desired_acl) and acl_fields(entry) == desired_acl[matched]:
            matched += 1
        else:
            changes.append(("DELETE", f"{ACL}/{entry['id']}", None))
    for entry in desired_acl[matched:]:
        changes.append(("POST", ACL, entry))
    return changes


def sync(intent, dry_run):
    client = Client()
    changes = plan(client, intent)
    print(f"Plan: {len(changes)} change(s)")
    for method, path, body in changes:
        payload = f" {body}" if body is not None else ""
        print(f"  {method} {path}{payload}")
    if not dry_run:
        for method, path, body in changes:
            client.request(method, path, body)
        if plan(client, intent):
            raise ValueError("Read-back differs from the desired intent.")
        print("Read-back matches intent.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intent")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    ok, message, intent = validate(args.intent)
    if not ok:
        print(f"INVALID: {args.intent} rejected by {MODULE.name}", file=sys.stderr)
        print(message, file=sys.stderr)
        return 1
    try:
        sync(intent, args.dry_run)
    except (OSError, KeyError, TypeError, ValueError, requests.RequestException) as exc:
        print(f"Sync failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
