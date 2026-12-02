import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import yaml

MODULE = Path(__file__).with_name("wic2005-intent.yang").resolve()


def to_json(intent):
    return {"wic2005-intent:intent": intent}


def validate(path, emit=None):
    try:
        intent = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
        data = json.dumps(to_json(intent), indent=2, allow_nan=False) + "\n"

        if emit:
            Path(emit).write_text(data, encoding="utf-8")

        with tempfile.TemporaryDirectory() as directory:
            instance = Path(directory) / "intent.json"
            instance.write_text(data, encoding="utf-8")
            result = subprocess.run(
                ["yanglint", "-t", "config", str(MODULE), str(instance)],
                capture_output=True,
                text=True,
            )
    except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        return False, str(exc), None

    diagnostic = result.stderr.strip() or result.stdout.strip()
    return result.returncode == 0, diagnostic, intent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("intent")
    parser.add_argument("--emit-json")
    args = parser.parse_args()

    ok, diagnostic, _ = validate(args.intent, args.emit_json)
    if ok:
        print(f"VALID: {args.intent}")
        return 0

    print(f"INVALID: {args.intent}")
    print(diagnostic)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())