import argparse
import os
import random
import time
import uuid

import requests
from validate import validate

VLANS = "/api/v1/vlans"
ACL = "/api/v1/acl/entries"


class Client:
    def __init__(self):
        self.url = os.environ.get("LAB_API_URL", "http://api:8000").rstrip("/")
        self.username = os.environ.get("LAB_USERNAME")
        self.password = os.environ.get("LAB_PASSWORD")
        if not self.username or not self.password:
            raise ValueError("Set LAB_USERNAME and LAB_PASSWORD first.")
        self.token = None

    @staticmethod
    def check_response(response):
        if not response.ok:
            raise ValueError(f"HTTP {response.status_code}: {response.text}")

    def login(self):
        response = requests.post(
            self.url + "/api/v1/auth/token",
            json={"username": self.username, "password": self.password},
            timeout=5,
        )
        self.check_response(response)
        self.token = response.json()["token"]
        print(f"Logged in as {self.username}", flush=True)

    def request(self, method, path, body=None):
        headers = {"Connection": "close"}
        if method == "POST":
            # Use the same key whenever this particular ACL creation is retried.
            headers["Idempotency-Key"] = uuid.uuid4().hex
        failures = 0
        refreshes = 0
        while True:
            if self.token is None:
                self.login()
            headers["Authorization"] = f"Bearer {self.token}"
            backoff = min(2**failures, 8) + random.random() / 4
            try:
                response = requests.request(
                    method, self.url + path, headers=headers, json=body, timeout=5
                )
            except (requests.ConnectionError, requests.Timeout):
                if failures == 7:
                    raise
                delay = backoff
                print(f"Response lost, retrying {method} {path}", flush=True)
            else:
                status = response.status_code
                if status == 401:
                    if refreshes == 8:
                        self.check_response(response)
                    refreshes += 1
                    self.token = None
                    continue
                if status == 404 and method == "DELETE":
                    return None
                if status not in (429, 503) or failures == 7:
                    self.check_response(response)
                    return response.json() if response.content else None

                delay = int(response.headers.get("Retry-After", "1"))
                if status == 503:
                    delay = max(delay, backoff)
                print(f"HTTP {status}, retrying {method} {path}", flush=True)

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
    current = {vlan["id"]: vlan["name"] for vlan in client.request("GET", VLANS)["items"]}
    current.pop(1, None)  # VLAN 1 belongs to the API.
    desired = {vlan["id"]: vlan["name"] for vlan in intent["vlans"]}

    changes = []
    for vid, name in sorted(desired.items()):
        if current.get(vid) != name:
            changes.append(("PUT", f"{VLANS}/{vid}", {"name": name}))
    for vid in sorted(current.keys() - desired.keys()):
        changes.append(("DELETE", f"{VLANS}/{vid}", None))

    desired_acl = [acl_fields(entry) for entry in intent["acl"]]
    matched = 0
    # The API appends new entries. Keep as much of the desired order as possible.
    for entry in client.request("GET", ACL)["items"]:
        if matched < len(desired_acl) and acl_fields(entry) == desired_acl[matched]:
            matched += 1
        else:
            changes.append(("DELETE", f"{ACL}/{entry['id']}", None))
    for entry in desired_acl[matched:]:
        changes.append(("POST", ACL, entry))

    return changes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("intent")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ok, diagnostic, intent = validate(args.intent)
    if not ok:
        print(f"INVALID: {args.intent} rejected by wic2005-intent.yang")
        print(diagnostic)
        return 1

    try:
        client = Client()
        changes = plan(client, intent)
        print(f"Plan: {len(changes)} change(s)")
        for method, path, body in changes:
            payload = f" {body}" if body is not None else ""
            print(f"  {method} {path}{payload}")
        if args.dry_run:
            return 0

        for method, path, body in changes:
            client.request(method, path, body)
        if plan(client, intent):
            raise ValueError("Read-back differs from the desired intent.")
        print("Read-back matches intent.")
        return 0
    except (OSError, KeyError, TypeError, ValueError, requests.RequestException) as exc:
        print(f"Sync failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())