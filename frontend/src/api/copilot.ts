import { z } from "zod"

const copilot = z.object({
  case_id: z.string(),
  language: z.string(),
  suggested_reply: z.string(),
  tips: z.array(z.string()),
  looked_up_facts: z.array(z.object({ label: z.string(), value: z.string(), source: z.string() })),
  recommended_action: z.object({
    text: z.string(),
    team: z.enum(["pm", "gx", "gc"]),
    rule_id: z.string().nullable(),
  }),
  source: z.enum(["gemini", "fallback"]),
  pending: z.boolean(),
})

/** What the AI suggests to the person who took over a case: tips, the facts it looked up, the next move and a reply. */
export type Copilot = z.infer<typeof copilot>

const feed = z.object({ ok: z.literal(true), copilot })

/**
 * Load the copilot's current advice on a case.
 * Any failure is read as "no advice", so the case screen simply shows no copilot rather than an error.
 *
 * @param caseId - A board case ("S01") or a live case ("case_…").
 * @returns The advice, or null when there is none.
 */
export async function loadCopilot(caseId: string, signal?: AbortSignal): Promise<Copilot | null> {
  try {
    const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/copilot`, {
      signal: signal ?? null,
      headers: { Accept: "application/json" },
    })
    if (!response.ok) return null
    const parsed = feed.safeParse(await response.json())
    return parsed.success ? parsed.data.copilot : null
  } catch (error) {
    // An aborted poll must not clear the widget; usePolled ignores thrown errors.
    if (signal?.aborted) throw error
    return null
  }
}
