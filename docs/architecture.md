# Architecture

Three layers take a guest problem from the first call to a closed ticket. They share one backend and feed each other.

```mermaid
flowchart TB
  subgraph L1["Layer 1: solve it without a person"]
    Phone["Guest phone call"] --> Voice["LiveKit voice agent<br/>Deepgram STT, Gemini, Gradium TTS"]
    Chat["Guest chat (OTA mock)"] --> ChatSvc["chat.py: Gemini with the same tools"]
    Voice -->|MCP, bearer token| Ops["Operations: 6 playbooks,<br/>verified-guest tools"]
    ChatSvc --> Ops
    Ops -->|send_guest_sms| Vonage["Vonage SMS"]
  end
  subgraph L2["Layer 2: copilot for the human"]
    Board["Staff board (React)"] -->|/api/cases/:id/copilot| Copilot["copilot.py: scoped dossier,<br/>structured Gemini output"]
    Board -->|/api/cases/:id/reply| Reply["Reply to guest thread, optional SMS"]
  end
  subgraph L3["Layer 3: detect and mutate tickets"]
    Detect["detectors.py: 4 ClickHouse SQL detectors"] --> Rules["rules.py: deterministic rules,<br/>Gemini only classifies event text"]
    Replay["Replay bar: POST /api/events"] --> Rules
    Rules --> Board
  Board -. known building cause .-> Ops
  end
  CH[("ClickHouse<br/>Arbio data, case_events, agent_traces")]
  SQ[("SQLite<br/>cases, tasks, board, outbox")]
  Ops --> SQ
  Rules --> SQ
  Copilot --> CH
  Detect --> CH
  SQ -. mirrored .-> CH
```

## Data stores

- **ClickHouse** holds the imported Arbio dataset and the analytics: detectors, event history, agent traces.
- **SQLite** (`api/state/cases.sqlite3`) holds the workflow state that changes: cases, tasks, decisions, messages, outbox. Every change is mirrored into ClickHouse `case_events`.

Imported tables: `reservations`, `units`, `properties`, `knowledge`, `cleaning_and_repairs`, `conversations`, `people`, `emails`, `smart_lock_devices`, `reservation_access_codes`, `reservation_entry_guides`, `source_snapshot`.

## How the layers feed each other

When Layer 3 knows why a building has no hot water, the Layer 1 agent tells the guest who reports it the cause and the expected time instead of troubleshooting (`api/backend/incidents.py`). A problem the agent can't fix becomes a live case on the board, where Layer 2 picks it up with the transcript and the facts the agent already looked up.

## Layer 1: playbooks

`api/backend/playbooks.py` holds six reviewed playbooks. Each is an ordered list of steps with allowed outcomes, terminal actions (`resolve`, `escalate`, `emergency`) and routing. The agent can only record an outcome the current step allows.

| Issue type | Playbook | Default team, priority |
|---|---|---|
| `wifi` | `wifi_connectivity_v1` | maintenance, normal |
| `heating` | `heating_hot_water_v1` | maintenance, high |
| `access` | `access_smart_lock_v2` | local operations, urgent |
| `cleaning` | `cleaning_complaint_v1` | cleaning, normal |
| `broken_item` | `missing_broken_item_v1` | maintenance, normal |
| `noise` | `noise_complaint_v1` | local operations, high |

- Hazard outcomes (gas, smoke, leak, trapped, violence) stop troubleshooting and give safety instructions. Some outcomes override team or priority: a gas alarm makes a heating ticket urgent.
- The same file holds the operating policy the copilot and rule engine read: scope per issue (`reservation`, `unit`, `building`), response targets (urgent: at once; high: within 2 hours; medium: same working day; low: within 24 hours), the owner repair limit per property (for example 300 EUR at Lindenhof, quoted from the property data), precedents and guest-wording guardrails. Where the data gives no number, the field says so.

## Layer 2: copilot

`api/backend/copilot.py` builds a dossier scoped to the case's reservation, unit, building and property: guest profile, lock and cleaning state, open cases nearby, matching knowledge articles, the playbook and the live transcript. There is no vector search, so facts from another apartment cannot leak in. Gemini returns structured JSON: a draft reply in the guest's language, two or three tips, the facts it looked up, and a recommended next action with the owning team.

## Layer 3: detectors and rules

Four SQL detectors in `api/backend/detectors.py` run on backend start and again after each replayed event. Each opens or updates a "Found by AI" case on the board. "Now" is the dataset snapshot time, not the wall clock.

| Detector | Finds |
|---|---|
| `low_lock_battery` | Lock battery under 15% before an arrival in the next 3 days |
| `double_booking` | Overlapping active reservations on one unit |
| `turnaround_clash` | Check-out, cleaning and next check-in too close together |
| `building_incident` | Open cases on two or more units in one building; widens scope to `building` and links the cases |

Rules in `api/backend/rules.py` change cases deterministically. Gemini only sorts free text into an event type; if that fails, a keyword list does. Each rule has an id, for example `rule.guest_waiting_escalates`, `rule.isp_outage_widens_to_building`, `rule.lock_battery_before_arrival`. The board shows the rule id and an explanation for each automatic change.

## Observability

`api/backend/telemetry.py` creates two ClickHouse tables:

- `case_events`: SQLite case and board events mirrored into ClickHouse.
- `agent_traces`: one row per MCP tool call, Gemini copilot call, chat call, event classification and detector run, with latency and outcome. Arguments and credentials are not stored.

[setup.md](setup.md#inspect-clickhouse) shows how to query them.

## Repository layout

```text
api/
├── backend/       # MCP server + staff HTTP API, playbooks, rules, detectors, copilot
├── voice-agent/   # LiveKit voice agent: phone calls and the browser call
├── data/          # Arbio's fictional dataset (JSON)
└── tests/         # backend tests (unittest)
frontend/
└── src/           # staff board; src/guest is the guest's phone for the demo
scripts/           # Doppler setup wizard
```
