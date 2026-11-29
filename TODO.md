# TODO — Arbio "From Guest Problem to Fixed" (3-Layer MVP)

Submission: **Sunday 14:00** (Code freeze: **12:00**).
Target build window: **2–3 hours (AI-assisted, parallelizable tracks)**.
Partner technologies (**5 / 4 minimum**): **Gradium**, **ClickHouse**, **Google DeepMind (Gemini)**, **Aikido**, **Vonage**.

---

## Step 0 — Baseline Merge & Security Gate (15 min)

- [x] Merge PR #5 into `main` using **"Create a merge commit"** (not squash — this auto-closes PR #2 and PR #4 cleanly) and pull `main`.
- [ ] Run `bash setup.sh`, `bash run-mcp.sh`, and `frontend` once to verify ClickHouse Docker and `ARBIO_LLM_MODEL` work end-to-end.
- [x] Connect **Aikido** to the GitHub repository (4th partner tech), run the scan, and fix any high/critical findings.

---

## Foundation — One Unified Backend on Arbio's Official Mock Data

All data comes from Arbio's official dataset (`api/data/*.json`). ClickHouse is the analytical/event/observability engine; SQLite (`api/backend/case_store.py`) is the transactional case/task/reply store (mirrored to ClickHouse `case_events`).

- [x] **Ingest all Arbio datasets into ClickHouse** (`api/backend/ingest.py`): add queryable tables for `cleaning_and_repairs`, `conversations`, `people`, and `emails` alongside existing `reservations`, `units`, `properties`, `knowledge`, `smart_lock_devices`, `reservation_access_codes`, and `reservation_entry_guides`.
- [x] **Add ClickHouse event & agent observability tables**: `case_events` (all case/ticket/message/rule events) and `agent_traces` (tool calls, Gemini copilot calls, latency, rule triggers — replaces Langfuse natively inside ClickHouse).
- [x] **Upgrade case store for multi-team tasks & seeding** (`api/backend/case_store.py`):
  - Add `tasks` table (multiple tasks per case across `pm` / `gx` / `gc`, with `state`, `owner`, `rule_id`), `scope` (`reservation` | `unit` | `building`), `related_case_ids`, and `found_by` (`guest` | `ai`).
  - Seed the board from Arbio's mock data (`frontend/src/data/snapshot.json` scenarios + live ClickHouse SQL detectors) on startup so **every** case on the board is 100% API-backed and persisted (no browser-only fake state).
- [x] **Enrich playbook ontology** (`api/backend/playbooks.py`): add `scope` rules (`reservation` / `unit` / `building`), **cost/approval limits** (e.g., repair > €250 needs owner approval; compensation caps), SLA targets, and guest wording guardrails.
- [x] **Complete the HTTP API** (`api/backend/mcp_server.py`, plus fix PR #5's CSRF/Origin & malformed-JSON checks):
  - `GET /api/cases`, `GET /api/cases/:id`, `GET /api/handled`
  - `POST /api/chat` (OTA guest chat turn — Airbnb/Booking mock)
  - `POST /api/cases/:id/messages` (ingest live voice call turns)
  - `POST /api/cases/:id/reply` (staff sends reply → guest thread + optional Vonage SMS)
  - `POST /api/cases/:id/tasks/:task_id` & `POST /api/cases/:id/decisions` (persist task ticks, decisions, take/resolve)
  - `POST /api/events` (inject live/replay event → runs ClickHouse detectors + rule engine)

---

## Layer 1 — Solve Guest Problems End-to-End Without a Person

Already ~85% built for voice (Gradium + Gemini + MCP). Add **Vonage SMS** and **Airbnb/Booking chat** reusing the exact same `Operations` engine.

- [x] Voice agent verification, Wi-Fi credentials, entry instructions, lock status snapshot, gated backup key-box, 6 deterministic playbooks, ticket creation, and "Done today" feed.
- [x] **Vonage SMS tool (`send_guest_sms`)** (5th partner tech — no 2FA needed):
  - Add `send_guest_sms(case_id, message_type, content)` using Vonage SMS REST API (with `VONAGE_DEMO_TO` env override so live demos text your phone reliably).
  - Update `api/voice-agent/arbio_integration.py` prompt so the voice agent offers/sends an SMS whenever it shares critical info (Wi-Fi password, backup key-box code, or open ticket summary) so the guest doesn't forget it.
- [x] **Wire `GuestThread` as a real Airbnb/Booking chat channel** (`frontend/src/guest/guest-thread.tsx` + `POST /api/chat`):
  - Add a reservation selector at the top (loaded from real Arbio reservations, since OTA threads already know the guest & booking).
  - Run Gemini with the same `Operations` tools: simple requests (Wi-Fi password, check-in info, house rules) auto-resolve in the guest's language and appear in **"Done today"**; unresolved/complex issues open/update a live case on the staff board.
- [x] **Stream live voice turns to the backend** (`api/voice-agent/agent.py`): push guest & assistant utterances to `POST /api/cases/:id/messages` as they happen.

---

## Layer 2 — Live Copilot for the Human Who Takes Over

**Architecture (Monday-ready, no vector RAG):** Do **not** use vector embeddings (small, hierarchy-scoped operational data risks cross-apartment leaks in RAG). Instead use **Deterministic Scoped Context Assembly + Structured Gemini Output**:

1. **Deterministic Case Dossier (ClickHouse + CaseStore):** Strictly scoped to the case's `reservation → unit → building → property → city`:
   - Guest profile (`preferredLanguage`, stay dates, channel, party/kids/pets, payment state)
   - Live unit state (`smart_lock_devices` battery/online, `cleaning_and_repairs` open jobs, sibling open cases in same unit/building)
   - Scoped `knowledge` articles (filtered by `unit / building / property / city` links — fits directly in context with zero cross-unit leakage)
   - Matching playbook ontology (steps tried, cost/approval cap, owning team, SLA)
   - Full live transcript (voice call or OTA chat)
2. **Structured Gemini Copilot (`response_schema` JSON, cached per `last_event_id`):**
   - `suggested_reply`: ready-to-send reply **in the guest's preferred language**, never asking them to repeat tried steps and never leaking internal notes
   - `tips`: 2–3 short in-the-moment coaching bullets (e.g., SLA urgency, owner approval threshold, linked boiler/lock guide)
   - `looked_up_facts`: exact cited operational facts (lock battery, open cleaning job, sibling building cases)
   - `recommended_action`: next move + owning team + playbook rule ID

**Tasks:**
- [x] Build `api/backend/copilot.py` implementing the Scoped Case Dossier + structured Gemini call (logged to ClickHouse `agent_traces`).
- [x] Render **live transcript** + compact **AI Copilot widget** (tips, cited facts, rule badge) on `CaseScreen` (`frontend/src/case/`), refreshed automatically as new call/chat turns arrive.
- [x] Wire `ReplyDock` (`frontend/src/case/reply-dock.tsx`) to `POST /api/cases/:id/reply`: persists the reply, displays it immediately in `GuestThread`, and optionally sends a Vonage SMS update.

---

## Layer 3 — Dynamic Ticketing & Proactive Detection (ClickHouse + Rule Engine)

ClickHouse powers cross-stream analytical detection, event history, and agent observability; a deterministic rule engine mutates tickets/tasks and attributes every automatic change to a rule.

- [x] **Write 4 real ClickHouse SQL detectors** (`api/backend/detectors.py`), run on startup and on every `POST /api/events`, opening/updating `"Found by AI"` cases:
  1. **Low lock battery (<15%) before an upcoming arrival** (`smart_lock_devices` ⋈ `reservations` — e.g. Lindenhof 11 at 9%, unit scope)
  2. **Double booking** (overlapping active `reservations` on the same unit — multi-reservation scope)
  3. **Check-out / check-in turnaround clash** (`reservations` ⋈ `cleaning_and_repairs` tight window — unit scope)
  4. **Building-wide incident** (2+ open cases/complaints in the same `parent` building within a rolling window — upgrades scope to `building`, links sibling cases, bumps priority)
- [x] **Build the deterministic Rule Engine** (`api/backend/rules.py`):
  - Uses Gemini **only** to classify free-text guest/external messages into a canonical event type (`guest_followup`, `hazard_reported`, `second_unit_affected`, `isp_outage`, `job_completed`, `guest_confirmed_fixed`).
  - Deterministic rules update urgency, scope, linked cases, and multi-team tasks, recording exact `rule_id` + human-readable explanation on the case timeline.
- [x] **Wire the Replay Bar** (`frontend/src/replay/replay-bar.tsx`) to post real events to `POST /api/events` so clicking **Next** triggers live ClickHouse detection + rule mutations + updated Gemini drafts across the board.
- [x] **Show rule attribution** on automatic board/task changes ("Why this changed: Rule X") and persist all task checkboxes & decisions via the API.

---

## Submission (Before Sunday 14:00)

- [x] Add `LICENSE` (MIT).
- [x] Rewrite `README.md`: problem overview, 3-layer architecture diagram, setup & run steps, API & MCP tool reference, playbook ontology, ClickHouse detectors/observability, and partner tech summary (including Aikido scan results).
- [ ] Verify GitHub repository is **public** with full source code.
- [ ] Record a **2-minute video demo** (Loom) walking through one continuous story:
  1. **0:00–0:35 — Layer 1:** Guest calls (Gradium + Gemini) or texts in `GuestThread` → Wi-Fi solved + **Vonage SMS** sent → lands in **"Done today"**; second issue escalates.
  2. **0:35–1:15 — Layer 2:** Human opens live case → sees live transcript + **Gemini Copilot** (in-the-moment tips, looked-up unit/lock facts, draft reply in guest's language) → sends reply back to guest.
  3. **1:15–1:50 — Layer 3:** ClickHouse `"Found by AI"` cases (9% lock battery, double booking, turnaround clash) + Replay Bar triggers a real building-wide event → ticket mutates itself (scope, urgency, multi-team tasks, rule attribution) → staff resolves.
  4. **1:50–2:00 — Wrap-up:** All 5 partner technologies + Monday-ready architecture.

---

## Partner Technologies (5 / 4 required)

- [x] **Gradium** — Real-time voice TTS for Layer 1 phone agent
- [x] **ClickHouse** — Full Arbio operational dataset, real-time SQL anomaly detectors, `case_events`, and `agent_traces` observability
- [x] **Google DeepMind (Gemini)** — Layer 1 voice/chat agent, Layer 2 structured copilot drafts & tips, Layer 3 free-text event classification
- [x] **Aikido** — Automated security scanning & remediation on the repo
- [x] **Vonage** — SMS delivery from the voice agent & staff board (Wi-Fi credentials, backup access steps, ticket updates)
