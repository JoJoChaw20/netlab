#!/usr/bin/env python3
"""Check an intent file against wic2005-intent.yang, with yanglint, before anything touches the network.

    python3 validate.py intent.yaml                     # exit 0 if valid, 1 if not
    python3 validate.py intent.yaml --emit-json x.json  # also write the JSON that was checked

The RULES live in your YANG module, not here. This script only translates intent.yaml into the
JSON encoding of your model (RFC 7951) and asks yanglint. Keep it that way: a rule checked in
Python instead of YANG doesn't count.

Based on the Week 8 assignment starter.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
MODULE = HERE / "wic2005-intent.yang"


def to_json(intent):
    """intent.yaml's structure -> RFC 7951 JSON for your module.

    Copy the values across as they are, even wrong ones: a VLAN 4095 in the YAML must reach
    yanglint as 4095, so that your model is what rejects it.
    """
    return {"wic2005-intent:intent": intent}


def validate(path, emit=None):
    """Return the verdict, diagnostics and the exact document validated."""
    try:
        intent = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))
        data = json.dumps(to_json(intent), indent=2, allow_nan=False)
        if emit:
            pathlib.Path(emit).write_text(data + "\n", encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            instance = pathlib.Path(directory) / "intent.json"
            instance.write_text(data, encoding="utf-8")
            result = subprocess.run(
                ["yanglint", "-t", "config", str(MODULE), str(instance)],
                capture_output=True,
                text=True,
            )
    except (OSError, yaml.YAMLError, TypeError, ValueError) as exc:
        return False, str(exc), None
    lines = (result.stderr + result.stdout).splitlines()
    diagnostic = "\n".join(line for line in lines if not line.startswith("YANGLINT[E]"))
    return result.returncode == 0, diagnostic.strip(), intent


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("intent")
    ap.add_argument("--emit-json", metavar="FILE")
    a = ap.parse_args()
    ok, msg, _ = validate(a.intent, a.emit_json)
    if ok:
        print(f"VALID: {a.intent} matches {MODULE.name}")
        return 0
    print(f"INVALID: {a.intent}")
    print(msg)
    return 1


if __name__ == "__main__":
    sys.exit(main())
