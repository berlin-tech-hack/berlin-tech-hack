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
- `api/voice-agent`: the LiveKit phone agent.
- `frontend`: the staff case board (Vite, React, bun).
- `TODO.md`: what is left for the MVP. `README.md`: setup and run.
