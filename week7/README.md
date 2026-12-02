# Week 7 · Sync the lab API with my intent

My `intent.yaml` defines six VLANs and four ACL rules for `10.19.0.0/16`. The sync client reads the API, compares it with the YAML, and prints a plan. On the fresh API, it renamed VLAN 10 to `admin`, created VLAN 30 for `guest-wifi`, removed the old VLAN 99, and added `guests-no-ssh` to block TCP port 22 from the guest network to the server network. VLAN 1 is reserved by the API.

## Retries and idempotency

GET is safe to repeat because it only reads. PUT can repeat the same VLAN update, and a DELETE that returns 404 means the VLAN or ACL entry is already gone. The client follows `Retry-After` for 429, backs off for 503 or a lost response, and logs in again when the API returns 401.

The VLAN API accepts PUT at a known ID. The ACL API assigns the ID after a POST, so the client creates one random idempotency key per logical ACL addition and reuses it on retries. A new key on every retry could create duplicates after a lost response. Reusing one key across separate runs could cause the API to replay an earlier operation.

Two clients can read the same starting state and build conflicting plans. An API that checks a configuration revision and applies the whole plan atomically could reject a stale plan before any changes are made.

## Evidence

| Run | Result |
| --- | --- |
| [Dry run](evidence/dry-run.txt) | 11 planned changes, 0 writes |
| [Apply](evidence/apply.txt) | Recovered from 429, 503 and lost responses. Read-back matched the intent and the audit showed 11 writes. |
| [Second run](evidence/second-run.txt) | 0 planned changes and 0 additional writes with simulated failures still enabled |
| [Token expiry](evidence/expiry.txt) | 3 logins with a 3-second token lifetime. Read-back matched the intent. |

The client reads `LAB_USERNAME` and `LAB_PASSWORD` from its environment. Bearer tokens stay in memory. The local test server comes from the [Week 7 lab starter](https://firdaussahran.github.io/wic2005/labs/week-07/labapi.py).

## AI use

I used ChatGPT to suggest the intent, provide the sync code and PowerShell commands, and draft this README. I pasted the files into my repo, ran the tests in Docker, and captured the actual output used as evidence.