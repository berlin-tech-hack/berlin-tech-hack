import { z } from "zod"

const reservation = z.object({
  id: z.string(),
  guest: z.string(),
  flat: z.string(),
  channel: z.string(),
  language: z.string(),
})

/** A current stay whose platform thread the demo can play. */
export type ChatReservation = z.infer<typeof reservation>

const reservations = z.object({ ok: z.literal(true), reservations: z.array(reservation) })

/** Load the stays that are current in the data snapshot, for the thread picker. */
export async function loadChatReservations(signal?: AbortSignal): Promise<ReadonlyArray<ChatReservation>> {
  const response = await fetch("/api/chat/reservations", { signal: signal ?? null, headers: { Accept: "application/json" } })
  if (!response.ok) throw new Error(`Reservations returned ${response.status}`)
  const parsed = reservations.safeParse(await response.json())
  if (!parsed.success) throw new Error("Reservations returned invalid data")
  return parsed.data.reservations
}

const turn = z.object({
  ok: z.literal(true),
  thread_id: z.string(),
  reply: z.string(),
  case_id: z.string().optional(),
  resolved: z.boolean().optional(),
  escalated: z.boolean().optional(),
})

/** The assistant's answer to one guest message. */
export type ChatTurn = z.infer<typeof turn>

/**
 * Send one guest message and wait for the assistant's reply; this takes a few seconds.
 *
 * @param reservationId - The stay the thread belongs to.
 * @param threadId - The thread from the previous reply, or null to start one.
 * @param text - What the guest wrote.
 */
export async function sendChat(reservationId: string, threadId: string | null, text: string): Promise<ChatTurn> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(threadId ? { reservation_id: reservationId, thread_id: threadId, text } : { reservation_id: reservationId, text }),
  })
  if (!response.ok) throw new Error(`Chat returned ${response.status}`)
  const parsed = turn.safeParse(await response.json())
  if (!parsed.success) throw new Error("Chat returned invalid data")
  return parsed.data
}
