# API reference

One Python server, `api/backend/mcp_server.py`, serves both surfaces below: the HTTP API the staff board reads, and the MCP tools the voice agent calls.

## Staff HTTP API

Local callers only. Browser POSTs from origins outside `ARBIO_UI_ORIGINS` are refused, and every body must be a JSON object.

| Route | Does |
|---|---|
| `GET /api/board` | Board cases with tasks, decisions, messages |
| `GET /api/cases` | Live voice and chat cases for staff |
| `GET /api/cases/:id` | One live case |
| `GET /api/handled` | Cases solved without a person ("Done today"); optional `date` |
| `GET /api/cases/:id/copilot` | Copilot answer for a case; returns a fallback at once while Gemini runs |
| `GET /api/chat/reservations` | Current stays for the guest chat picker |
| `POST /api/chat` | One guest chat turn: `reservation_id`, `thread_id`, `text` |
| `POST /api/cases/:id/advance` | Staff takes or advances a live case (`by`) |
| `POST /api/cases/:id/tasks/:task_id` | Set a task `state` (`open` or `done`) |
| `POST /api/cases/:id/decisions` | Record a decision; `null` undoes it |
| `POST /api/cases/:id/messages` | Add a message: `text`, `kind` (`guest`, `auto`, `staff`), `who` |
| `POST /api/calls/:call_id/turns` | One spoken turn from the phone agent (`role`, `text`; MCP bearer token). Held until the call has a case, then stored with credentials redacted |
| `POST /api/voice/token` | Start a browser call from the guest thread: `reservation_id` of a current stay. Binds a new call id to that booking on the server and returns `url`, `token` and `call_id`. The token dispatches the agent (`AGENT_NAME`), which skips `verify_guest` and greets the guest by first name |
| `POST /api/cases/:id/reply` | Staff reply into the guest thread; `sms: true` also texts the guest through Vonage |
| `POST /api/events` | `{replay: "next"}` plays the next scripted event, or `{case_id, text}` injects one |
| `POST /api/replay/reset` | Reset the replayed day and remove the cases opened by calls and chats |

## MCP tools

Endpoint `http://127.0.0.1:8000/mcp` (streamable HTTP). Every call needs the bearer token and a call id header. The voice worker sets both; the model never sees them. Verification lasts 30 minutes per call id.

| Tool | Arguments | Result |
|---|---|---|
| `verify_guest` | `booking_reference`, `last_name` | Mock booking match |
| `get_reservation` | none | Dates and listing |
| `get_apartment` | none | Unit, Wi-Fi network, router location |
| `get_wifi_credentials` | none | Wi-Fi password of the verified stay |
| `get_guest_access_instructions` | none | Entry steps and eligible code |
| `get_lock_status` | none | Timestamped lock snapshot for the guest's access path |
| `get_backup_key` | `case_id` | Backup key-box, only at the access playbook's backup step |
| `search_knowledge` | `query` | Up to three scoped knowledge summaries; records an answered call or opens a follow-up when none match |
| `handoff_guest_question` | `request` | Guest Communication ticket for a verified request that needs a person, such as compensation. `request` says what the guest wants in a few words and becomes the card's title |
| `start_support_case` | `issue_type` | Open or resume a case, returns the next step. When the board already holds a building-wide cause for this problem, it returns that cause to tell the guest and opens no case |
| `record_case_step` | `case_id`, `step_id`, `outcome`, `notes` | Record an allowed outcome, returns the next step |
| `resolve_case` | `case_id`, `resolution` | Close a confirmed fix |
| `escalate_case` | `case_id`, `summary` | One ticket routed to a team and priority |
| `queue_guest_update` | `case_id`, `update_type`, `consent_confirmed` | Queue a confirmation in the email outbox (no email is sent) |
| `get_case_status` | `case_id` | Case, timeline, ticket, updates |
| `send_guest_sms` | `case_id`, `message_type` | Texts the guest: `wifi`, `backup_access` or `ticket_summary`; the server writes the text |

Sensitive reads are audited without storing the secret. See [security.md](security.md) for what the model can and cannot see.
