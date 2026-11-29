import { z } from "zod"

const call = z.object({
  ok: z.literal(true),
  url: z.string(),
  token: z.string(),
  call_id: z.string(),
})

/** What the browser needs to join one voice call with the phone agent. */
export type VoiceCall = z.infer<typeof call>

/**
 * Ask the backend to start a call for this stay; the backend binds the booking and dispatches the agent.
 *
 * @param reservationId - The stay whose guest is calling.
 */
export async function startVoiceCall(
  reservationId: string
): Promise<VoiceCall> {
  const response = await fetch("/api/voice/token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reservation_id: reservationId }),
  })
  const body: unknown = await response.json().catch(() => null)
  const parsed = call.safeParse(body)
  if (parsed.success) return parsed.data
  const error = z.object({ error: z.string() }).safeParse(body)
  throw new Error(
    error.success
      ? error.data.error
      : `The call service returned ${response.status}.`
  )
}
