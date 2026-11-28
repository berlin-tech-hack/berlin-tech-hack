# Arbio — ClickHouse + MCP + LiveKit

Three-step milestone: import the actual fictional Arbio dataset, expose four guest-scoped tools over MCP, and connect them to your existing voice pipeline. Gemini 3.8 Flash (LiveKit Inference) is the text LLM; direct Gradium remains TTS; Deepgram remains STT. No second LLM, fine-tuning, or vector database.

## Run on your Mac

Requirements: Docker Desktop with Compose v2 running, Python 3.10+ (3.12 recommended for a fresh environment), network access to GitHub/Docker Hub/PyPI and your already working LiveKit + Gradium credentials. Ports 8123 and 8000 must be free. All server ports bind to localhost. Run the scripts from the extracted `arbio-reasoning` folder.

### 1 — ClickHouse and import

```bash
bash setup.sh
```

This generates local database passwords and an MCP token in root `.env`, starts ClickHouse 25.8, installs backend dependencies and downloads the official dataset from `https://github.com/Namainchick/arbio-bbh-2026/tree/main/data`. It imports the four core files as query tables (indexed identifiers + original JSON) and archives all eleven JSON files, including scenario definitions, in a separate `source_snapshot` table. MCP never queries that archive. The dataset is not bundled because the development container cannot download GitHub files. If GitHub access fails, clone the repo on your machine, copy its `data/` directory into this folder, and run setup again. The snapshot time is read from `_meta.json` (2026-11-28 10:00 CET in the inspected source). No future scenario event is replayed.

Expected upstream core counts at the time of writing: 95 reservations, 10 units, 11 city/property/building records, 18 knowledge entries. The script prints actual counts. To inspect your local database:

```bash
docker compose exec clickhouse clickhouse-client --user arbio --password
```

Enter `CH_PASSWORD` from root `.env` when prompted, then:

```sql
USE arbio;
SHOW TABLES;
SELECT count() FROM reservations;
SELECT count() FROM units;
SELECT count() FROM properties;
SELECT count() FROM knowledge;
```

Re-import with MCP stopped: `backend/.venv/bin/python backend/ingest.py` (or add `--download` to refresh). Each table is exchanged separately; do not re-import while handling calls. The Compose volume survives restart. Avoid `docker compose down -v` unless you intend to delete the database. Do not edit generated secrets without updating your database configuration.

### 2 — Start the Arbio MCP server

Terminal 1, from project root:

```bash
bash run-mcp.sh
```

Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, local only). Tools:

| Tool | Model-supplied arguments | Result |
|---|---|---|
| `verify_guest` | `booking_reference`, `last_name` | mock booking match for current snapshot and call |
| `get_reservation` | none | dates, check-in/out, listing, status |
| `get_apartment` | none | unit name, city, Wi-Fi SSID, router location |
| `search_knowledge` | `query` | up to three relevant scoped reviewed summaries |

The MCP API bearer token and random call ID are set by the client, not the LLM. They are checked for every tool invocation. Verification is stored server-side per call for 30 minutes. The reader is granted SELECT on the four query tables only. No raw SQL tool is exposed. Booking reference plus surname is only a mock check; it is not sufficient authentication in a real guest system. No access codes, Wi-Fi passwords, contact details, raw operational notes or scenario events are returned. Knowledge is intentionally restricted to six manually reviewed article summaries and matching revision/link scope; other articles are not exposed yet. No write tools or real escalation yet. Treat all summaries as draft guidance to validate with Arbio.

### 3 — Test without calling your phone

Terminal 2, from project root, while MCP is running:

```bash
backend/.venv/bin/python backend/smoke_test.py
```

This tests real database queries and MCP discovery, failure before verification, incorrect surname, successful verification, scoped retrieval, and isolation across two independent call IDs. It prints a fictional booking reference and surname selected from an active snapshot reservation. Use those exact details during your phone demo. It does not call Gemini, LiveKit, or Gradium.

### 4 — Connect the working voice agent

**Option A — run the included updated voice agent (recommended if you want a separate clean copy).** Stop your old worker with Ctrl+C. From project root:

```bash
bash setup-voice.sh
open -e voice-agent/.env
```

Copy the working LiveKit URL/key/secret and Gradium API key from your existing project's `.env`. Keep the same `AGENT_NAME=arbio-python-agent` (or the exact value in your dispatch rule) and your preferred `GRADIUM_VOICE`. Root `.env` is automatically loaded for the MCP token; no separate Gemini API key is required with managed inference. If your project doesn't offer the default model, set `ARBIO_LLM_MODEL` to a supported text Gemini model. Do not run both workers under the same name.

Terminal 2:

```bash
bash voice-agent/run.sh
```

**Option B — retain your already working Python code.** Back it up first. Copy `voice-agent/arbio_integration.py` into your old project next to `agent.py`. In the old virtual environment run `python -m pip install 'livekit-agents[mcp]~=1.8.0'`. Add `MCP_API_TOKEN` (from this project's root `.env`), `ARBIO_MCP_URL=http://127.0.0.1:8000/mcp` and `ARBIO_LLM_MODEL=google/gemini-3.8-flash` to the old `.env`. Do not change your `build_tts()`.

In your old `agent.py`, after loading dotenv:

```python
from arbio_integration import PROMPT, arbio_tools, arbio_llm
```

Replace `llm=build_llm()` in the session with `llm=arbio_llm()`. In the `PhoneAssistant` constructor set:

```python
super().__init__(instructions=PROMPT, tools=arbio_tools())
```

Then restart your existing worker normally. This creates a separate MCP client with a random call ID for every new agent instance. Keep the backend on the same machine as the worker for localhost access. The included agent already contains these changes and retains the direct Gradium metric logging from the successful test.

### 5 — Phone demo

Call the existing LiveKit number. Say: “I'm having trouble with Wi-Fi.” When asked, provide the fictional booking reference and surname printed by the smoke test. The agent should retrieve the reservation and apartment, search for applicable guidance, and give a grounded answer (or acknowledge missing information). Terminal 1 should show `verify_guest ok=True`, `get_reservation ok=True`, `get_apartment ok=True` and a `search_knowledge matches=...` line. The agent should still show `GRADIUM TTS` metrics. No ticket will actually be created in this version. Some bookings have no relevant reviewed article; this is intentional, and the agent should not fabricate instructions.

## Tests and limitations

Run offline unit tests (no external dependencies):

```bash
python3 -m unittest discover -s tests -v
```

Verified in the development container: Python compilation, shell syntax and four unit tests using a fixture repository. The real ClickHouse/MCP smoke test and telephone integration have not been executed because the container has no Docker, network dependency installation, or service credentials. Upstream schemas were inspected via the public raw JSON sources. The setup downloads them on your machine; this is not a verified immutable snapshot, so schema drift may require changes. This is a local hackathon prototype, not a production-ready authorization system. Before real use: strong authentication, scoped DB views/PII protection, rate limits across sessions, TLS and authenticated remote MCP transport, operational policy approval, durable case state, transactional ticket writes, and tests for interruption/idempotency. Disable or appropriately configure session recording for real guests; LiveKit logs may contain transcripts and caller numbers.

## Sources
- https://github.com/Namainchick/arbio-bbh-2026/tree/main/data
- https://docs.livekit.io/agents/logic/tools/mcp/
- https://docs.livekit.io/agents/models/inference/
- https://docs.livekit.io/agents/models/tts/gradium/

## Next milestone

Add validated issue playbooks, smart lock diagnostics and a ticket state machine with safe write tools. ClickHouse remains the retrieval and event-history store; consider a transactional store for authoritative mutable ticket state. No vector database until retrieval evaluation demonstrates the need.
