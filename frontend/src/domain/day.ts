import type { Case, CaseId, Message } from "./case"
import * as Clock from "./clock"
import type { ClockMinutes } from "./clock"

/** Something the data pack says happens later on the snapshot day. */
export type DayEvent = {
  readonly at: string
  readonly caseId: CaseId
  readonly text: string
}

/**
 * Tell the time on the snapshot day once some events have happened.
 *
 * @param start - The time of the snapshot.
 * @param events - The day's events, in order.
 * @param applied - How many of them have happened.
 * @returns The time of the latest event that happened, or the snapshot time.
 */
export function clockAfter(start: ClockMinutes, events: ReadonlyArray<DayEvent>, applied: number): ClockMinutes {
  const last = events[applied - 1]
  return (last && Clock.find(last.at)) ?? start
}

// Events are written "Anna: Any news?"; a speaker who is one of the case's guests makes it the guest's own words.
function toMessage(c: Case, event: DayEvent): Message {
  const split = /^([^:]{1,40}): (.+)$/s.exec(event.text)
  const who = split?.[1] ?? ""
  const text = split?.[2] ?? event.text
  const isGuest = c.guests.some((g) => g.first === who)
  return { at: event.at, who, kind: isGuest ? "guest" : "event", text }
}

/**
 * Add the events that have happened to a case's history.
 *
 * @param c - The case as it was at the snapshot.
 * @param events - The day's events, in order.
 * @param applied - How many of them have happened.
 * @returns The case with those events appended to its messages.
 */
export function withEvents(c: Case, events: ReadonlyArray<DayEvent>, applied: number): Case {
  const mine = events.slice(0, applied).filter((e) => e.caseId === c.id)
  if (mine.length === 0) return c
  const added = mine.map((e) => toMessage(c, e))
  const wroteAgain = new Set(added.filter((m) => m.kind === "guest").map((m) => m.who))
  // The waiting time was measured at the snapshot; once a guest writes again it is no longer the right figure.
  const guests = c.guests.map((g) => (wroteAgain.has(g.first) ? { ...g, waited: null } : g))
  return { ...c, guests, messages: [...c.messages, ...added] }
}
