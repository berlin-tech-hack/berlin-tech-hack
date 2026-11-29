# Working on this repository

This is a hackathon project. Submission is Sunday 14:00, code freeze 12:00.

## Speed comes first

A working demo beats a well-built one. Before writing anything, ask whether the demo is worse without it. If not, leave it out.

- Build the smallest thing that makes the next demo step work, then stop.
- Prefer a hard-coded value, a fixed template or a local file over a new service, table or abstraction.
- Do not add layers, options, configuration or error handling for cases the demo will not hit.
- Do not refactor code that already works, and do not tidy code you are not changing.
- Do only what was asked. If you see something else worth doing, say so and let a person decide.
- If a shortcut would embarrass us on stage (wrong data shown, a crash, a leaked guest credential), say so; otherwise take it.

## Tests

- No frontend tests. Do not add any. Check frontend changes with `bun run typecheck`, `bun run lint` and by looking at the page.
- Backend tests exist and stay: `python3 -m unittest discover -s api/tests`. Add one only when it guards guest data or the case workflow.

## Layout

- `api/backend`: MCP server for the voice agent, plus the small HTTP API the staff board reads.
- `api/voice-agent`: the LiveKit voice agent. It answers phone calls and the browser call from the guest thread; `POST /api/voice/token` in the backend starts the browser call, already bound to the guest's booking.
- `frontend`: the staff case board (Vite, React, bun). `src/guest` is the guest's phone for the demo: chat and voice call. "Guest beside the board" in the sidebar shows both at once for recording.
- `api/backend/playbooks.py` and `rules.py`: what to do in a case. Playbooks are the steps the agent may take with a guest; rules change tickets when an event arrives. Change behaviour there, not in prompts.
- `api/backend/incidents.py`: a building-wide cause the board already knows is what the agent tells a guest who reports it, before any playbook starts.
- `TODO.md`: what is left for the MVP. `README.md`: setup and run.
