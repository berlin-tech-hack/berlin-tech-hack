# Arbio cases

The staff tool for the Arbio track: a board of guest problems sorted by whose move it is, and a case screen where one is worked on.

```bash
bun install
bun run dev        # http://localhost:5173
bun run typecheck
bun run lint
bun run build
```

## What is in here

- `src/domain/` holds the rules, with no React in it: which column a case is in for each desk (`lane.ts`), deadlines (`due.ts`), what a decision sets in motion (`decision.ts`), replaying the day (`day.ts`), and the parser for the data (`snapshot.ts`).
- `src/board/`, `src/case/`, `src/guest/`, `src/replay/`, `src/frame/` are the screens.
- `src/components/ui/` is shadcn/ui on Base UI. The activity list uses the UI SDK timeline (`@ui-sdk/react`).
- `src/data/snapshot.json` is the data: 14 cases at Saturday 28 November 2026, 10:00, and nine later events. The backend seeds the board from it on first start.

## Connected to the backend

`src/api/` calls the staff HTTP API (see [docs/api.md](../docs/api.md)); Vite proxies `/api` to port 8000. The board, decisions, replies and ticked to-dos persist in the backend. `src/guest` is the guest's phone for the demo: a chat on `POST /api/chat` and a browser call through LiveKit. There are no frontend tests by design.

## Fonts

Arbio's typefaces are licensed, so `public/fonts` is git-ignored. To get them locally, run
`python3 -I scripts/extract-arbio-fonts.py /path/to/guest-reservation-page-mock.html`. Without them the app falls back to Helvetica Neue.
