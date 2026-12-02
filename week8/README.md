# Week 8 · Give the network intent a schema

This lab adds a YANG model to my Week 7 intent for `10.19.0.0/16`. `validate.py` converts the YAML to JSON and runs yanglint. `sync.py` checks the verdict before reading credentials, contacting the API, or printing a plan.

## Evidence

| Check | Result |
| --- | --- |
| [Schema tests](evidence/tests.txt) | The valid intent passed and all 22 invalid fixtures were rejected. |
| [Validation gate](evidence/gate.txt) | VLAN 4095 was rejected with exit code 1, both with and without credentials. Neither run printed a plan. |
| [Revision check](evidence/update.txt) | The unchanged intent passed both revisions. Revision 2 also accepted a note, and pyang flagged the narrowed VLAN range as breaking. |
| [Host-bits test](evidence/host-bits.txt) | Yanglint accepted `10.19.40.5/24`. The API returned HTTP 422. |

## Reflection

1. **Host bits.** The model checks IPv4 prefix syntax and whether the prefix is inside my address block. Checking whether all host bits are zero would take awkward XPath arithmetic or patterns for every prefix length. The API can enforce this with its IP library for every client.

2. **A shared class model.** The controller could keep an allocation list that maps each student to their assigned block. A `leafref` could tie the intent to an owner, and a `must` rule could compare the first two octets for the class's fixed `/16` blocks. The controller should look up the authenticated student's allocation so editing the YAML cannot change it.

3. **Read-only API data.** The ACL ID assigned by the API, the OS version reported by device inventory, and the audit write count could all be `config false`.

4. **A more useful 422 response.** The schema can identify the failing field, `/wic2005-intent:intent/vlans/id`, and report the stable rule tag `vlan-id-range`. It can also tell the client that the intent accepts IDs from 2 to 4094. The current API returns a plain error message about the request.

5. **Compatibility.** Raising the minimum VLAN ID to 11 would reject my existing VLAN 10 before sync could plan any changes. Adding the optional `note` leaf lets the existing file pass as-is and leaves the API payloads unchanged.

6. **Measured round-trip time.** RTT is operational state because the device measures it. I would define it as `config false`, specify a unit such as milliseconds, and read it from the NMDA `<operational>` datastore.

## AI use

I used ChatGPT to provide the YANG model, validator and sync edits, test fixture commands, compatibility check, and README draft. I pasted the changes, ran the checks in Docker, and saved my actual terminal output as evidence. The test runner came from the WIC2005 Week 8 lab.