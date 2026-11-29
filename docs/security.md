# Security and guest data

## What the agent can see

- The model never sees other bookings, contact details or raw operational notes. Every MCP tool answers only for the verified stay bound to the call id.
- The voice worker sets the bearer token and call id. The model never sees either, so it cannot switch to another guest.
- Verification lasts 30 minutes per call id. A browser call is bound to its booking on the server when `POST /api/voice/token` starts it.
- The backup key-box code is released only at the access playbook's backup step.
- Sensitive reads (Wi-Fi password, access code, key-box) are audited without storing the secret. Spoken turns are stored with credentials redacted, and `agent_traces` stores no arguments or credentials.
- The voice agent reads ClickHouse through a read-only user limited to guest-scoped tables.
- SMS text is written by the server from a fixed `message_type`; the model cannot write free text to a phone. Every demo text goes to `VONAGE_DEMO_TO`.
- The agent never takes a decision that costs money. A compensation request becomes a ticket for a person (`handoff_guest_question`).
- After five failed verification attempts on one call, verification refuses any more and the guest needs a person.

## Staff API and secrets

- The HTTP API binds to localhost. Browser POSTs from origins outside `ARBIO_UI_ORIGINS` are refused, and a body that isn't a JSON object is rejected.
- Secrets live in Doppler or in a local `api/.env` with mode 600. `setup.sh` generates the local passwords and token; none are in the repository.

## Aikido scan results

The first scan (29 Nov) reported two high-severity findings. Both are fixed in PR #21, and the rescan confirms it.

| Finding | Severity | State |
|---|---|---|
| `mcp` Python package affected by 3 CVEs (CVE-2026-115563 and two more) | High | Fixed: minimum version raised to 1.30 |
| Third-party GitHub Actions not pinned in `claude-review.yml` | High | Fixed: pinned to commit SHAs |
| GitHub organisation has no IP allow list | Medium | Open: an organisation setting, not part of this code |
| String in the demo dataset (`units.json`) flagged as a generic API key | Low | Open: fictional demo data |
| `actions/checkout` keeps git credentials in the workflow | Low | Open |
| URL built from configuration in `gemini.py` and `arbio_integration.py` flagged as possible SSRF | Low | Open: the URL comes from environment settings, not from a request |

After the fixes: 0 critical, 0 high, 1 medium, 3 low.

## Known limits

- Booking reference plus surname is a mock check, not real authentication.
- The "Call guest line" button in the guest thread trusts the local staff UI to pick the reservation, as the chat does. It stands in for the guest's own platform login.
- A browser call from the guest thread (29 Nov) ran end to end with live keys: agent captions, MCP tool calls and live turns on the case. It was tested with typed text only. Spoken input through a real microphone was not tested.
