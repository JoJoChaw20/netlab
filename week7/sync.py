import argparse
import ipaddress
import os
import random
import re
import time
import uuid
from pathlib import Path

import requests
import yaml

VLANS = "/api/v1/vlans"
ACL = "/api/v1/acl/entries"


def load_intent(path):
    intent = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(intent, dict):
        raise ValueError("Intent must be a YAML mapping.")

    owner = intent["student_id_last4"]
    if not isinstance(owner, str) or not re.fullmatch(r"[0-9]{4}", owner):
        raise ValueError("student_id_last4 must be four digits in quotes.")
    block = ipaddress.ip_network(f"10.{int(owner[-2:])}.0.0/16")

    vlans = intent["vlans"]
    if len(vlans) < 6 or len({vlan["id"] for vlan in vlans}) != len(vlans):
        raise ValueError("Use at least six VLANs with distinct IDs.")
    for vlan in vlans:
        if type(vlan["id"]) is not int or not 2 <= vlan["id"] <= 4094:
            raise ValueError("VLAN IDs must be integers from 2 to 4094.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", vlan["name"]):
            raise ValueError(f"Invalid name for VLAN {vlan['id']}.")

    acl = intent["acl"]
    if len(acl) < 4 or {entry["action"] for entry in acl} != {"permit", "deny"}:
        raise ValueError("Use at least four ACL entries, including permit and deny.")
    if not any("port" in entry for entry in acl):
        raise ValueError("At least one ACL entry must specify a port.")
    for entry in acl:
        for field in ("src", "dst"):
            if not ipaddress.ip_network(entry[field]).subnet_of(block):
                raise ValueError(f"{field} must be a network within {block}.")
        protocol = entry.get("protocol", "any")
        if protocol not in ("tcp", "udp", "icmp", "any"):
            raise ValueError(f"Unknown protocol {protocol}.")
        if "port" in entry:
            port = entry["port"]
            if protocol not in ("tcp", "udp") or type(port) is not int or not 1 <= port <= 65535:
                raise ValueError("Only TCP or UDP can specify a port, from 1 to 65535.")
    return intent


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

    try:
        intent = load_intent(args.intent)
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
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError, requests.RequestException) as exc:
        print(f"Sync failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())