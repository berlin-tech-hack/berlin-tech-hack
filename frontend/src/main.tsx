import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import "./index.css"
import { App } from "./app"
import raw from "./data/snapshot.json"
import * as Snapshot from "./domain/snapshot"

const root = document.getElementById("root")
if (!root) throw new Error("index.html has no #root element")

const snapshot = Snapshot.parse(raw)

createRoot(root).render(
  <StrictMode>
    {snapshot._tag === "ok" ? (
      <App snapshot={snapshot.value} />
    ) : (
      <main className="mx-auto max-w-xl p-10">
        <h1 className="text-2xl">The case data could not be read</h1>
        <ul className="mt-4 list-disc space-y-1 ps-5 text-sm text-muted-foreground">
          {snapshot.error.issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      </main>
    )}
  </StrictMode>,
)
