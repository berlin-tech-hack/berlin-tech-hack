# Tech stack

## Partner technologies

| Partner | Role here | Code | State |
|---|---|---|---|
| [ClickHouse](https://clickhouse.com/docs) | Arbio dataset, four SQL detectors, `case_events` and `agent_traces` | `api/backend/ingest.py`, `detectors.py`, `telemetry.py` | In use |
| [Google Gemini](https://ai.google.dev/gemini-api/docs) | Staff copilot (structured JSON), guest chat with tool calls, event classifier. Runs on Vertex AI. The voice LLM runs through LiveKit Inference | `api/backend/gemini.py`, `copilot.py`, `chat.py`, `rules.py` | In use |
| [LiveKit](https://docs.livekit.io/agents/) | Voice agent runtime, speech-to-text and LLM routing, MCP client, browser call | `api/voice-agent/` | In use |
| [Gradium](https://gradium.ai) | Text-to-speech for the voice agent | `api/voice-agent/agent.py` | In use |
| [Vonage](https://developer.vonage.com/en/messaging/sms/overview) | `send_guest_sms` MCP tool and `sms: true` on the reply route. Every demo text goes to `VONAGE_DEMO_TO` | `api/backend/sms.py` | In use. A text from this code reached a phone on 29 Nov |
| [Aikido](https://www.aikido.dev) | Security scan of the repository on every push: dependencies, code, secrets, GitHub Actions | GitHub integration | In use. See [security.md](security.md) |

## Models

| Use | Default | Override |
|---|---|---|
| Copilot, chat, classifier | `gemini-3.5-flash`, low thinking level (answered in about two seconds in our tests) | `ARBIO_COPILOT_MODEL`, `ARBIO_CHAT_MODEL`, `ARBIO_CLASSIFIER_MODEL` |
| Voice LLM | `google/gemini-3.8-flash` through LiveKit Inference | `ARBIO_LLM_MODEL` |
| Speech-to-text | `deepgram/nova-3-general` through LiveKit Inference | `STT_MODEL` |
| Text-to-speech | Gradium default model and voice | `GRADIUM_MODEL`, `GRADIUM_VOICE` |

## Backend (Python)

| Library | Used for |
|---|---|
| [`mcp`](https://github.com/modelcontextprotocol/python-sdk) ≥ 1.30 | MCP server (streamable HTTP) for the voice agent's tools |
| [`clickhouse-connect`](https://clickhouse.com/docs/integrations/python) | ClickHouse queries and inserts |
| [`google-auth`](https://googleapis.dev/python/google-auth/latest/) | OAuth token for Vertex AI from a service-account key |
| `python-dotenv` | Reads `api/.env` |
| Standard library | HTTP API, SQLite case store, Gemini and Vonage REST calls (`urllib`, no SDK) |

## Voice agent (Python)

| Library | Used for |
|---|---|
| [`livekit-agents`](https://docs.livekit.io/agents/) 1.8 with the `gradium`, `silero` and `mcp` plugins | Agent session, voice activity detection, TTS, MCP tool calls |

## Frontend (TypeScript)

| Library | Used for |
|---|---|
| [React 19](https://react.dev) | UI |
| [Vite 8](https://vite.dev) | Dev server with `/api` proxy, build |
| [Tailwind CSS 4](https://tailwindcss.com) | Styling |
| [shadcn/ui](https://ui.shadcn.com) on [Base UI](https://base-ui.com) | Components |
| [`livekit-client`](https://docs.livekit.io/reference/client-sdk-js/) | Browser call from the guest thread |
| [Zod 4](https://zod.dev) | Parsing API and snapshot data |
| `@ui-sdk/react` | Activity timeline |
| `lucide-react` | Icons |

## Tooling

| Tool | Used for |
|---|---|
| Docker Compose | Runs ClickHouse 25.8 locally (`api/compose.yaml`) |
| [Doppler](https://docs.doppler.com) | Shares API keys across the team (`scripts/doppler-setup.sh`) |
| bun | Frontend package manager and scripts |
| TypeScript 6, ESLint 10, Prettier | Frontend checks |
| GitHub Actions | Claude review on every pull request (`.github/workflows/claude-review.yml`); deploy of `main` to a team server (`deploy.yml`) |
