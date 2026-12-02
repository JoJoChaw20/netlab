# Week 8 · Give your intent a schema

My intent uses six VLANs and four ordered ACL entries within `10.19.0.0/16`. The Week 7 baseline lives in [week7](../week7). Week 8 copies that intent and replaces the Python rules in the sync client with a YANG gate. The gate validates the exact YAML document that the sync client will use, before it looks up credentials, reads the API or builds a plan.

## Run the checks

In the course's `yanglab` container, install `pyang`, `PyYAML` and `requests` with pip, plus `libyang3-tools` with apt. From this folder, run:

```sh
pyang --strict wic2005-intent.yang
pyang -f tree wic2005-intent.yang
python3 validate.py intent.yaml --emit-json /tmp/intent.json
sh run_tests.sh
M=/usr/local/share/yang/modules
pyang -P "$M/ietf" --check-update-from old/wic2005-intent.yang wic2005-intent.yang
```

To run sync against the lab API, fetch the course's [labapi.py](https://firdaussahran.github.io/wic2005/labs/week-07/labapi.py) into `week7/` and start it with `python3 labapi.py --id 5019`. In Docker, join both containers to `apilab` and name the API container `api`. Set `LAB_USERNAME` and `LAB_PASSWORD` in the client environment using the lab credentials. `LAB_API_URL` defaults to `http://api:8000`. Set it to `http://127.0.0.1:8000` if both scripts are running on the same machine outside Docker.

```sh
python3 sync.py tests/bad-vlan-4095.yaml --dry-run
env -u LAB_USERNAME -u LAB_PASSWORD python3 sync.py tests/bad-vlan-4095.yaml --dry-run
python3 sync.py intent.yaml --dry-run
python3 sync.py intent.yaml
```

## Rules and evidence

| Rule | YANG statement |
| --- | --- |
| Six or more VLANs with distinct IDs from 2 to 4094 | `min-elements`, `key "id"` and `range` |
| Required VLAN names, 1–32 letters, digits, hyphens or underscores | `mandatory`, `length` and `pattern` |
| Four or more ACL entries with unique descriptions | `min-elements` and `key "description"` |
| Required source and destination IPv4 prefixes within the assigned /16 | `mandatory`, `inet:ipv4-prefix` and a pattern that constrains the first two octets and prefix length |
| At least one permit, one deny and one port | Three `must` expressions on the intent container |
| Protocol defaults to `any`. A port belongs on TCP or UDP, in the range 1–65535 | `enumeration`, `default`, `when` and `range` |

[tests.txt](evidence/tests.txt) records the fixtures and the first diagnostic for each rejection. [gate.txt](evidence/gate.txt) shows zero HTTP requests for invalid intent with and without credentials. [update.txt](evidence/update.txt) records the revision check and a breaking change in a scratch copy. [api.txt](evidence/api.txt) shows the dry run, an apply with retries, the empty second plan, and the host-bits experiment.

## Reflection

1. **Prefix syntax and host bits.** Yanglint accepted `10.19.40.5/24`. It has the right IPv4 prefix syntax and is within my block, but the host bits are nonzero. The lab API returned HTTP 422 because it uses strict network parsing. Checking the host bits in YANG would take awkward XPath arithmetic or many patterns for different prefix lengths. The API's CIDR parser is a better place for that semantic check because it can enforce the same rule for every client.

2. **A shared model for the class.** I would store each owner's assigned subnet in an allocation list managed by the controller and link each intent to its owner with a `leafref`. If every block is a /16, YANG can use a `must` expression to compare the first two octets of each ACL prefix with the allocation and enforce a minimum prefix length of 16. For blocks of arbitrary lengths, the controller can perform the subnet-containment check with its IP library. The controller should use the authenticated owner's allocation so editing the YAML cannot change which block the user is allowed to use.

3. **Read-only data in the Week 7 API.** The ACL entry ID assigned by the controller, the installed OS version reported by the device inventory, and the audit log's write count would all be `config false`. Each is returned by the API as a result or an observation.

4. **A more useful 422.** For VLAN 4095, the schema can give the failing node path `/wic2005-intent:intent/vlans/id`, the rule tag `vlan-id-range`, and the exact intent range of 2–4094. That tells the client which model field to fix and gives it a stable tag it can handle programmatically. The Week 7 API returns a plain message about the VLAN ID in the request, and its resource range starts at 1.

5. **What would break an existing client.** Raising the minimum VLAN ID to 11 would reject the existing intent containing VLAN 10 before sync could plan it. Pyang flagged the narrowed range. Revision 2 only adds the optional `note` string. The original YAML passes both revisions, and a note describes the intent without changing the VLAN or ACL payloads. The second sync run confirmed there were zero new writes.

6. **Measured round-trip time.** RTT is operational state because it comes from a measurement. I would define a `round-trip-time` leaf with `config false` and a unit such as milliseconds, then read it from the NMDA `<operational>` datastore.

## AI use

I used ChatGPT (Codex) to draft the Week 7 baseline intent and sync client, write the Week 8 YANG model, adapt the course validator and test runner, add the gate, prepare the fixtures and revision comparison, run the tests against yanglint and the course API, and draft this README. The evidence files contain output from those runs. The [Week 8 course lab](https://firdaussahran.github.io/wic2005/weeks/week-08/#assignment--give-your-intent-a-schema) supplies the starter validator and test runner.
