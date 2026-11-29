# Arbio: from guest problem to fixed

**Live demo: [arbio.fabiogaliano.com](https://arbio.fabiogaliano.com)**

> The site sits behind a Cloudflare Access sign-in page, but the access policy lets anyone in. Sign in when it asks and you reach the board. Every push to `main` deploys it ([deploy.yml](.github/workflows/deploy.yml)).

A guest calls at 23:00: the Wi-Fi is down. The agent checks the booking, walks them through the router, and texts them the password. The case is closed before anyone on staff sees it.

Built at Berlin Tech Hack for Arbio, a holiday-apartment operator whose staff answer the same guest problems all day and find building-wide faults late. Three layers take a problem from the first call to a closed ticket:

1. **Solve it without a person.** A phone agent and a guest chat fix routine problems (Wi-Fi, door codes, heating) with the same guest-scoped tools.
2. **Back up the person who takes over.** A staff board shows the live transcript, the facts already looked up, and a draft reply in the guest's language.
3. **Find problems before guests report them.** SQL detectors on ClickHouse spot a dying lock battery, a double booking, or a building-wide outage, and explicit rules update the tickets.

The AI talks and drafts. It does not decide. Every step the agent can take comes from a reviewed playbook, and every automatic ticket change names the rule that made it. The agent never takes a decision that costs money.

## Architecture

```mermaid
flowchart LR
  Guest["Guest: phone or chat"] --> Agent["Voice agent (LiveKit, Gradium)<br/>Chat (Gemini)"]
  Agent -->|MCP, guest-scoped tools| Ops["Backend: 6 playbooks"]
  Ops -->|SMS| Vonage["Vonage"]
  Ops --> Board["Staff board (React)<br/>Gemini copilot"]
  Detect["ClickHouse detectors<br/>+ rule engine"] --> Board
  Board -. known building cause .-> Ops
```

The full diagram, data stores and request flow are in [docs/architecture.md](docs/architecture.md).

## Quick start

You need Docker Desktop, Python 3.10+ and bun. API keys are optional for the board, but you need them for Gemini, SMS and voice.

```bash
bash scripts/doppler-setup.sh          # optional: shared API keys
bash setup.sh                          # ClickHouse, Python venv, dataset import
bash run-mcp.sh                        # backend on :8000
cd frontend && bun install && bun run dev   # staff board on http://localhost:5173
```

Voice agent, environment variables and tests are covered in [docs/setup.md](docs/setup.md).

## Try the demo

1. Open the board, either on [arbio.fabiogaliano.com](https://arbio.fabiogaliano.com) or locally. Pick **Guest beside the board** in the sidebar to see the guest's phone next to the staff view.
2. In the guest thread, pick a stay and ask for the Wi-Fi password. The case closes on its own and shows up under **Done today**.
3. Report something the agent can't fix. A live case opens on the board, and the copilot already has the facts and a draft reply.
4. Click **Next** on the Replay bar. A scripted event arrives, and a rule changes the ticket's scope, urgency and tasks, with its rule id shown.
5. Look at the **Found by AI** cases: what the ClickHouse detectors found in Arbio's data before any guest called.

## Built with

| Technology | What it does here |
|---|---|
| [ClickHouse](https://clickhouse.com/docs) | Arbio dataset, four SQL detectors, event history and agent traces |
| [Google Gemini](https://ai.google.dev/gemini-api/docs) | Staff copilot (structured JSON), guest chat, event classification, voice LLM |
| [LiveKit Agents](https://docs.livekit.io/agents/) | Voice agent runtime, speech-to-text (Deepgram), MCP client |
| [Gradium](https://gradium.ai) | Text-to-speech for the voice agent |
| [Vonage SMS API](https://developer.vonage.com/en/messaging/sms/overview) | Texts the guest their Wi-Fi password, backup access steps or ticket summary |
| [Aikido](https://www.aikido.dev) | Security scan on every push; both high findings fixed |
| [Model Context Protocol](https://modelcontextprotocol.io) | 16 guest-scoped tools the voice agent calls |
| React 19, Vite, Tailwind, shadcn/ui | Staff board and guest phone |

Versions, libraries and where each one lives in the code: [docs/tech-stack.md](docs/tech-stack.md).

## Documentation

| Doc | Read it for |
|---|---|
| [docs/architecture.md](docs/architecture.md) | The three layers, data stores, playbooks, detectors, rules, observability |
| [docs/api.md](docs/api.md) | Staff HTTP API and MCP tool reference |
| [docs/tech-stack.md](docs/tech-stack.md) | Every partner technology, framework, library and tool, with its role |
| [docs/security.md](docs/security.md) | How guest data is protected, and the Aikido scan results |
| [docs/setup.md](docs/setup.md) | Full setup, voice agent, environment variables, tests |
| [frontend/README.md](frontend/README.md) | Layout of the staff board code |

## Limits

- Local prototype. Booking reference plus surname is a mock check, not real authentication.
- Email updates go to an outbox; nothing is sent.
- All data is Arbio's fictional dataset in `api/data/`. The guest names are made up.

## License

MIT. See [LICENSE](LICENSE).
