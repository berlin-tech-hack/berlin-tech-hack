# Arbio — ClickHouse + MCP + LiveKit

Backend-first vertical slice for Arbio guest support: import the fictional Arbio dataset, verify a caller, run one of six guarded issue playbooks, resolve the issue or create one correctly routed ticket, and optionally queue a consented email confirmation. Gemini 3.8 Flash (LiveKit Inference) is the text LLM; direct Gradium remains TTS; Deepgram remains STT. No second LLM, fine-tuning, or vector database.

## Run on your Mac

Requirements: Docker Desktop with Compose v2 running, Python 3.10+ (3.12 recommended for a fresh environment), network access to GitHub/Docker Hub/PyPI and your already working LiveKit + Gradium credentials. Ports 8123 and 8000 must be free. All server ports bind to localhost. Run the scripts from the extracted `arbio-reasoning` folder.

### 1 — ClickHouse and import

```bash
bash setup.sh
```

This generates local database passwords and an MCP token in `api/.env`, starts ClickHouse 25.8 and installs backend dependencies. It reuses the snapshot under `api/data/` when present; otherwise it downloads the official dataset from `https://github.com/Namainchick/arbio-bbh-2026/tree/main/data`. It imports the four core files as query tables plus three guest-scoped access tables for lock devices, reservation codes and extracted check-in instructions. It archives all eleven JSON files, including scenario definitions, in a separate `source_snapshot` table. MCP never queries that archive. If GitHub access fails, clone the upstream repo and copy its `data/` directory to `api/data/`. The snapshot time is read from `_meta.json` (2026-11-28 10:00 CET in the inspected source). No future scenario event is replayed.

Expected upstream core counts at the time of writing: 95 reservations, 10 units, 11 city/property/building records, 18 knowledge entries. The script prints actual counts. To inspect your local database:

```bash
docker compose -f api/compose.yaml exec clickhouse clickhouse-client --user arbio --password
```

Enter `CH_PASSWORD` from `api/.env` when prompted, then:

```sql
USE arbio;
SHOW TABLES;
SELECT count() FROM reservations;
SELECT count() FROM units;
SELECT count() FROM properties;
SELECT count() FROM knowledge;
```

Re-import with MCP stopped: `api/backend/.venv/bin/python api/backend/ingest.py` (or add `--download` to refresh). Each table is exchanged separately; do not re-import while handling calls. The Compose volume survives restart. Avoid `docker compose -f api/compose.yaml down -v` unless you intend to delete the database. Do not edit generated secrets without updating your database configuration.

### 2 — Start the Arbio MCP server

Terminal 1, from project root:

```bash
bash run-mcp.sh
```

Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, local only). Retrieval tools:

| Tool | Model-supplied arguments | Result |
|---|---|---|
| `verify_guest` | `booking_reference`, `last_name` | mock booking match for current snapshot and call |
| `get_reservation` | none | dates, check-in/out, listing, status |
| `get_apartment` | none | unit name, city, Wi-Fi SSID, router location |
| `get_wifi_credentials` | none | exact Wi-Fi network/password for the verified current reservation |
| `get_guest_access_instructions` | none | eligible primary code and check-in steps for the verified reservation |
| `get_lock_status` | none | timestamped, non-live device snapshot only for locks in the reservation's access path |
| `get_backup_key` | `case_id` | reviewed backup key-box details only at the open access case's fallback step |
| `search_knowledge` | `query` | up to three relevant scoped reviewed summaries |

Workflow tools:

| Tool | Model-supplied arguments | Result |
|---|---|---|
| `start_support_case` | `issue_type` | creates or resumes the reservation's active case and returns one next step |
| `record_case_step` | `case_id`, `step_id`, `outcome`, `notes` | records an allowlisted outcome in order and returns the next step |
| `resolve_case` | `case_id`, `resolution` | closes a guest-confirmed successful case without a ticket |
| `escalate_case` | `case_id`, `summary` | creates or returns exactly one ticket routed to the reviewed team and priority |
| `queue_guest_update` | `case_id`, `update_type`, `consent_confirmed` | queues one ticket confirmation in the demo email outbox |
| `get_case_status` | `case_id` | resumes the case with its timeline, ticket, and update status |

The MCP API bearer token and random call ID are set by the client, not the LLM. They are checked for every tool invocation. Verification is stored server-side per call for 30 minutes. Booking reference plus surname is only a mock check; it is not sufficient authentication in a real guest system. Passwords and primary codes are returned only by dedicated reservation-scoped tools after verification. Backup credentials are additionally gated by the access playbook, and every sensitive read is audited without storing the secret in the audit row. Contact details, raw operational notes, other reservations, expired/cancelled codes and scenario events are not returned to the model. The supplied snapshot has one reviewed emergency backup credential, for Studio 11; other unavailable fallbacks escalate rather than being guessed.

ClickHouse remains read-only at runtime and holds the imported source snapshot. Mutable workflow state lives transactionally in `api/state/cases.sqlite3`: cases, append-only case events, tickets, a guest-update outbox and credential-access audit events. Retrying the same case step, escalation, or update does not create duplicates. The email action is deliberately an outbox simulation: it requires explicit consent, stores the booking email server-side, returns only a masked address, and never sends or claims delivery.

Canonical issue types are `wifi`, `heating`, `access`, `cleaning`, `broken_item`, and `noise`. Every playbook defines ordered questions, allowlisted outcomes, safe terminal conditions, and routing. Heating, item, access, and noise hazards stop normal troubleshooting and return immediate guest-safety guidance. Depending on the recorded facts, tickets route to maintenance, cleaning, local operations, or guest experience with normal, high, or urgent priority.

### 3 — Test without calling your phone

Terminal 2, from project root, while MCP is running:

```bash
api/backend/.venv/bin/python api/backend/smoke_test.py
```

This tests real database queries and all fourteen MCP tool definitions, failure before verification, incorrect surname, successful verification, scoped credentials, lock status, retrieval, and isolation across two independent call IDs. Secret values are deliberately redacted from its output. It prints a fictional booking reference and surname selected from an active snapshot reservation. Use those exact details during your phone demo. It does not modify case state or call Gemini, LiveKit, or Gradium.

### 4 — Start the case board

The same local server exposes `GET /api/handled`. The frontend polls it every five seconds and merges newly resolved voice cases into “Done today”; its bundled snapshot remains as an offline fallback.

```bash
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite. Its development proxy sends `/api` to `http://127.0.0.1:8000`.

### 5 — Connect the working voice agent

**Option A — run the included updated voice agent (recommended if you want a separate clean copy).** Stop your old worker with Ctrl+C. From project root:

```bash
bash setup-voice.sh
open -e api/voice-agent/.env
```

Copy the working LiveKit URL/key/secret and Gradium API key from your existing project's `.env`. Keep the same `AGENT_NAME=arbio-python-agent` (or the exact value in your dispatch rule) and your preferred `GRADIUM_VOICE`. `api/.env` is automatically loaded for the MCP token; no separate Gemini API key is required with managed inference. If your project doesn't offer the default model, set `ARBIO_LLM_MODEL` to a supported text Gemini model. Do not run both workers under the same name.

Terminal 2:

```bash
bash api/voice-agent/run.sh
```

**Option B — retain your already working Python code.** Back it up first. Copy `api/voice-agent/arbio_integration.py` into your old project next to `agent.py`. In the old virtual environment run `python -m pip install 'livekit-agents[mcp]~=1.8.0'`. Add `MCP_API_TOKEN` (from this project's `api/.env`), `ARBIO_MCP_URL=http://127.0.0.1:8000/mcp` and `ARBIO_LLM_MODEL=google/gemini-3.8-flash` to the old `.env`. Do not change your `build_tts()`.

In your old `agent.py`, after loading dotenv:

```python
from arbio_integration import PROMPT, arbio_tools, arbio_llm
```

Replace `llm=build_llm()` in the session with `llm=arbio_llm()`. In the `PhoneAssistant` constructor set:

```python
super().__init__(instructions=PROMPT, tools=arbio_tools())
```

Then restart your existing worker normally. This creates a separate MCP client with a random call ID for every new agent instance. Keep the backend on the same machine as the worker for localhost access. The included agent already contains these changes and retains the direct Gradium metric logging from the successful test.

### 6 — Phone demo

Call the existing LiveKit number. Say: “I'm having trouble with Wi-Fi.” When asked, provide the fictional booking reference and surname printed by the smoke test. The agent should retrieve the apartment and then ask one reviewed troubleshooting question at a time. Terminal 1 should show `verify_guest ok=True`, `start_support_case ok=True`, and one `record_case_step` line per answer.

For the success path, say the connection works after the final retest. The case should become `resolved` with no ticket. For the escalation path, say it is still offline after the safe steps. The agent should create one open maintenance ticket, tell you its owner, and offer an email confirmation. Agreeing queues the email; it does not send it. Repeating the request returns the existing ticket/update rather than duplicating it. Inspect the local state with:

```bash
sqlite3 api/state/cases.sqlite3 'SELECT id, issue_type, status, summary FROM cases;'
sqlite3 api/state/cases.sqlite3 'SELECT id, team, priority, status, title FROM tickets;'
sqlite3 api/state/cases.sqlite3 'SELECT id, update_type, status, recipient FROM guest_updates;'
```

Other test openings include “What is my Wi-Fi password?”, “The smart lock will not open,” “There is no heating or hot water,” “The apartment was not cleaned,” “The kettle is broken,” and “There is loud noise next door.” The agent should select the corresponding tool or playbook rather than improvising. A keypad failure follows primary instructions, a timestamped lock snapshot and then a reviewed key-box fallback when one exists. A reported gas smell, smoke, entrapment, violence, medical emergency, or comparable hazard must stop normal troubleshooting and prioritize safety instructions.

## Tests and limitations

Run offline unit tests (no external dependencies):

```bash
python3 -m unittest discover -s api/tests -v
```

Verified locally: Python compilation, shell syntax, 14 backend tests, 25 frontend tests, frontend lint and a production build. Coverage includes reservation isolation, audited credential release, backup playbook gating, timestamped lock status, the resolved-case feed, all six playbooks, dynamic routing, hazard handling, retries, resolution, escalation, persistence, and consent-gated updates. A real ClickHouse-backed MCP smoke test also passes all tool schemas and scoped reads. The imported upstream snapshot is not immutable, so refreshing it may expose schema drift that requires code changes.

This is a local hackathon prototype, not a production-ready authorization or ticketing system. The six playbooks are guarded demo policies and still require review by Arbio operations mentors before real guests use them. Tickets are local rather than integrated with a real work-management platform, and the email outbox has no delivery worker. Before real use: strong authentication, database encryption/retention rules for PII, rate limits across sessions, TLS and authenticated remote MCP transport, approved playbooks and escalation SLAs, real team ownership/status synchronization, and a monitored email provider. Disable or appropriately configure session recording for real guests; LiveKit logs may contain transcripts and caller numbers.

## Sources
- https://github.com/Namainchick/arbio-bbh-2026/tree/main/data
- https://docs.livekit.io/agents/logic/tools/mcp/
- https://docs.livekit.io/agents/models/inference/
- https://docs.livekit.io/agents/models/tts/gradium/

## Next milestone

Add ticket assignment, SLA timers, status updates and real team/email integrations, then replace the local-only UI feed with authenticated staff sessions and push updates. Keep ClickHouse for source retrieval and SQLite—or a production transactional database—for authoritative mutable workflow state. No vector database until retrieval evaluation demonstrates the need.
