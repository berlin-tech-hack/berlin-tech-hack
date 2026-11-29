import { z } from "zod"

import type { Decision } from "@/domain/decision"
import { parse, type Snapshot } from "@/domain/snapshot"

/** The scripted board cases and the decisions taken on them. */
export type Board = {
  readonly snapshot: Snapshot
  readonly decisions: Readonly<Record<string, Decision>>
  /** False while the bundled snapshot is shown because the backend has not answered: changes then stay in this tab. */
  readonly saved: boolean
  /** How many of the day's events the backend has applied; their messages are already in the cases. */
  readonly applied: number
}

const feed = z.object({
  ok: z.literal(true),
  snapshot: z.unknown(),
  decisions: z.record(z.string(), z.object({ way: z.enum(["main", "alt"]), time: z.string().nullable() })),
  applied: z.number().int().nonnegative().optional(),
})

/** Load the board cases, their tasks, messages and decisions as the backend has stored them. */
export async function loadBoard(signal?: AbortSignal): Promise<Board> {
  const response = await fetch("/api/board", { signal: signal ?? null, headers: { Accept: "application/json" } })
  if (!response.ok) throw new Error(`Board returned ${response.status}`)
  const parsed = feed.safeParse(await response.json())
  if (!parsed.success) throw new Error("Board returned invalid data")
  const snapshot = parse(parsed.data.snapshot)
  if (snapshot._tag === "err") throw snapshot.error
  return { snapshot: snapshot.value, decisions: parsed.data.decisions, saved: true, applied: parsed.data.applied ?? 0 }
}

async function post(path: string, body: unknown): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error(`${path} returned ${response.status}`)
}

/**
 * Save a task as done or open again.
 *
 * @param caseId - The board case.
 * @param taskId - The task's backend id.
 * @param state - The task's new state.
 * @param by - Who did it, as shown next to the task, or null when it is open again.
 */
export function tickTask(caseId: string, taskId: string, state: "open" | "done", by: string | null): Promise<void> {
  return post(`/api/cases/${encodeURIComponent(caseId)}/tasks/${encodeURIComponent(taskId)}`, { state, by })
}

/**
 * Save the decision on a board case, or take it back.
 *
 * @param caseId - The board case.
 * @param decision - The decision taken, or null to undo it.
 * @param by - Who decided.
 */
export function decideCase(caseId: string, decision: Decision | null, by: string): Promise<void> {
  return post(`/api/cases/${encodeURIComponent(caseId)}/decisions`, { decision, by })
}

/** Let the next event of the day happen on the backend, which runs the rules and the detectors on it. */
export function nextEvent(): Promise<void> {
  return post("/api/events", { replay: "next" })
}

/** Put the board back to the start of the day, so the demo can be run again. */
export function resetDay(): Promise<void> {
  return post("/api/replay/reset", {})
}
