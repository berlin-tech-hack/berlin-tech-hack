# Web performance review

Measured a production Vite build of `54653e9` in the local preview with the running backend, Chromium 152, a 1280 × 800 viewport, and default local network and CPU conditions. The initial navigation, seat picker, case screen, and Guest thread were checked. Browser performance entries, request headers, and build output provide the evidence below.

## Core Web Vitals

| Metric | Local observation | Field rating |
| --- | --- | --- |
| LCP | 204 ms on one navigation | Unrated |
| CLS | 0 from observed shifts without recent input during the first 12.3 s | Unrated |
| INP | No qualifying entry in the sampled interactions at the 16 ms observer threshold | Unrated |

First Contentful Paint was 204 ms. Two shifts totaling 0.019 were recorded with `hadRecentInput` and excluded from CLS. These are single-session observations. Field ratings use the 75th percentile across visits. Lighthouse, a full DevTools trace, throttled mobile, production delivery, and field data were unavailable for this pass. [Web Vitals definitions](https://web.dev/articles/vitals), [Chrome performance tracing](https://developer.chrome.com/docs/devtools/performance), [Lighthouse scoring](https://developer.chrome.com/docs/lighthouse/performance/performance-scoring)

## Findings

### P1 — The board transfers about 1 MB per idle minute per tab

The browser made five successful requests each to `/api/board`, `/api/cases`, and `/api/handled` within about 12.3 seconds. The board response was 52,076 bytes uncompressed and consecutive GETs returned identical bodies. At one poll every three seconds, that is about 1.04 MB of board response bodies per minute per tab, excluding headers. Each request reconstructs case documents, tasks, and events. [Poll interval](../../frontend/src/api/use-polled.ts#L12-L36), [feed subscriptions](../../frontend/src/app.tsx#L27-L34), [backend board assembly](../../api/backend/board.py#L187-L232), [staff response headers](../../api/backend/mcp_server.py#L33-L43)

Start with a private board revision that changes on every board mutation and lets the client skip unchanged snapshots. Keep immediate refreshes after writes. Measure bytes and backend work across one idle minute and a replay step before choosing any further changes to polling. A hidden-tab pause with an immediate refresh on return is a smaller option if the need is limited to background traffic.

### P2 — Three font requests return the app HTML in a clean build

The CSS declares three licensed font files. The build warned that all three URLs were unresolved. The browser still issued all three font requests, and each returned a 399-byte body. The preview's SPA fallback served `text/html` on an explicit font URL check, so the browser used the fallback font stack. The missed requests are small in this run. Keep those faces in a stylesheet that is loaded only when the matching licensed assets are provisioned, or use the fallback stack for the demo build. [Font declarations and fallback](../../frontend/src/index.css#L5-L28), [font setup](../../frontend/README.md#fonts)

## Build and accessibility checks

- Vite 8 production output contains one 601.02 kB JS chunk and one 43.47 kB CSS file. On the measured navigation, the browser received about 191 kB of compressed JS and 8.2 kB of compressed CSS body data. The CSS and module script started together, and the first API requests started around 207–209 ms. No external font or script origin appeared in the request list. The [React review](react-best-practices-review.md) describes a candidate split for the initial JS.
- The accessibility tree exposed names for both navigation buttons and the seat picker. Opening the picker moved focus to an option. The Guest thread check found named reservation and message controls, with zero duplicate IDs or broken active ARIA references in that view. Contrast and complete keyboard traversal remain unchecked.
