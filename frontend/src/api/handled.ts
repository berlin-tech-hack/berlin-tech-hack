import { z } from "zod"

import { liveCaseSchema, toCase } from "@/api/cases"
import type { CaseId } from "@/domain/case"
import type { Handled } from "@/domain/snapshot"

const feed = z.object({
  ok: z.literal(true),
  items: z.array(
    z.object({
      id: z.string(),
      at: z.string(),
      text: z.string(),
      flat: z.string(),
      case: liveCaseSchema.nullable().optional(),
    }),
  ),
})

/** Load the voice-agent cases resolved today. */
export async function loadHandled(signal?: AbortSignal): Promise<ReadonlyArray<Handled>> {
  const response = await fetch("/api/handled", { signal: signal ?? null, headers: { Accept: "application/json" } })
  if (!response.ok) throw new Error(`Handled feed returned ${response.status}`)
  const parsed = feed.safeParse(await response.json())
  if (!parsed.success) throw new Error("Handled feed returned invalid data")
  return parsed.data.items.map(({ id, at, text, flat, case: completed }) => ({
    id: id as CaseId,
    at,
    text,
    flat,
    case: completed ? toCase(completed) : null,
  }))
}

/** Put live results first while preserving the static demo entries as an offline fallback. */
export function mergeHandled(
  fallback: ReadonlyArray<Handled>,
  live: ReadonlyArray<Handled>,
): ReadonlyArray<Handled> {
  const seen = new Set<string>()
  return [...live, ...fallback].filter((item) => {
    const key = `${item.at}\u0000${item.text}\u0000${item.flat}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}
