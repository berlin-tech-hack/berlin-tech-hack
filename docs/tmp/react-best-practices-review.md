# React best practices review

Reviewed the staff board, case screen, and Guest thread at `54653e9`. Evidence comes from the component and request paths, a Vite production build, and read-only browser navigation.

## Findings

### P1 — Skip state updates from unchanged polls

`App` starts three independent feeds on mount. Each successful poll publishes its result. The board feed parses and rebuilds a fresh snapshot, invalidating the derived case list and causing the visible board to regroup and sort its cards even when the server returns byte-identical data. The case and guest views also sit below those root subscriptions. Two consecutive local GETs returned identical bodies for each feed. [App subscriptions](../../frontend/src/app.tsx#L27-L51), [polling hook](../../frontend/src/api/use-polled.ts#L12-L42), [board decoder](../../frontend/src/api/board.ts#L23-L31), [lane rendering](../../frontend/src/board/board.tsx#L78-L103)

Preserve the prior value at the polling boundary when the feed is unchanged. If the API introduces a revision or private conditional response, check it before decoding the snapshot. Preserve the immediate refresh path after writes and check that replay, guest replies, and live calls still appear. Confirm the result with React Profiler over several idle polling cycles and one real data update.

### P2 — Test a lazy boundary at the case screen

The board eagerly loads both `CaseScreen` and `GuestThread`, including the case activity timeline. The Vite build shipped one 601.02 kB minified JS chunk (192.84 kB gzip). Measure a `React.lazy` boundary around `CaseScreen` with a localized `Suspense` fallback so the sidebar remains interactive. Measure both initial JS and first case-open latency, since opening a case is a primary workflow. The build size is a baseline and savings from splitting remain unmeasured. [Eager imports](../../frontend/src/app.tsx#L8-L17), [view selection](../../frontend/src/app.tsx#L63-L74), [case timeline import](../../frontend/src/case/activity.tsx#L1)

### P2 — Reuse the guest reservation list across view switches

The guest conversation already survives a switch to Cases, but the reservation list lives inside the unmounted view. Switching Guest thread → Cases → Guest thread issued two `/api/chat/reservations` requests. Retain the last successful list for the app session so the selected reservation is immediately visible on return. Preserve a refresh path for updates and retry after a failed initial load. [View selection](../../frontend/src/app.tsx#L63-L74), [reservation state and effect](../../frontend/src/guest/guest-thread.tsx#L78-L106)

## Patterns to keep

The bundled snapshot renders while the backend is pending or unavailable. The three startup requests start independently, and case advice and guest reservations are fetched when their views mount. The polling hook aborts obsolete requests and skips ticks while one request is in flight. The keyed case screen deliberately resets per-case input when switching cases. [Startup](../../frontend/src/main.tsx#L4-L17), [polling lifecycle](../../frontend/src/api/use-polled.ts#L20-L41), [case key](../../frontend/src/app.tsx#L68-L71), [Copilot request](../../frontend/src/case/copilot.tsx#L22-L25)
