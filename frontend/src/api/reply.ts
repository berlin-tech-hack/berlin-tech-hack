import { z } from "zod"

const answer = z.object({
  ok: z.literal(true),
  sms: z.object({ sent: z.boolean(), to: z.string(), error: z.string().optional() }).optional(),
})

/** How the text message to the guest went, when one was asked for. */
export type SmsOutcome = { readonly sent: boolean; readonly to: string; readonly error: string | null }

/**
 * Send a reply to the guest as the signed-in person; the backend adds it to the case's messages.
 *
 * @param caseId - A board case ("S01") or a live case ("case_…").
 * @param text - The reply.
 * @param by - Who sends it.
 * @param sms - Also text the guest.
 * @returns The text message's outcome, or null when the backend did not report one.
 */
export async function sendReply(caseId: string, text: string, by: string, sms: boolean): Promise<SmsOutcome | null> {
  const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/reply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(sms ? { text, by, sms } : { text, by }),
  })
  if (!response.ok) throw new Error(`Reply returned ${response.status}`)
  const parsed = answer.safeParse(await response.json())
  if (!parsed.success) throw new Error("Reply returned invalid data")
  const outcome = parsed.data.sms
  return outcome ? { sent: outcome.sent, to: outcome.to, error: outcome.error ?? null } : null
}
