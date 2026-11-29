import * as Clock from "./clock"
import type { ClockMinutes } from "./clock"

/** When a case has to be handled by. */
export type Due =
  | { readonly _tag: "Now" }
  | { readonly _tag: "By"; readonly time: ClockMinutes }
  | { readonly _tag: "Loose"; readonly text: string }

/** How loudly a deadline is shown: only "now" gets the pill, "close" is black, "later" is grey. */
export type Tier = "now" | "close" | "later"

/** Whether this deadline represents a phone conversation that is happening now. */
export function isLiveCall(due: Due): boolean {
  return due._tag === "Loose" && due.text.toLowerCase() === "live call"
}

// Arbio handles high-urgency cases within two hours, so a deadline inside that window stops being grey.
const CLOSE_WINDOW = 120

/**
 * Read a deadline as the fixture writes it: "now", "before 18:00", "today", "within 24 h".
 *
 * @param text - The deadline text.
 * @returns The deadline as a typed value.
 */
export function parse(text: string): Due {
  if (text.trim().toLowerCase() === "now") return { _tag: "Now" }
  const time = Clock.find(text)
  return time === null ? { _tag: "Loose", text: text.trim() } : { _tag: "By", time }
}

/**
 * Decide how loudly a deadline is shown at a given moment.
 *
 * @param due - The deadline.
 * @param now - The current time on the snapshot day.
 * @returns The tier the deadline falls in.
 */
export function tier(due: Due, now: ClockMinutes): Tier {
  if (due._tag === "Now") return "now"
  if (due._tag === "Loose") return "later"
  if (due.time <= now) return "now"
  return due.time - now <= CLOSE_WINDOW ? "close" : "later"
}

/**
 * Word a deadline for a card or a case.
 *
 * @param due - The deadline.
 * @param now - The current time on the snapshot day.
 * @returns Short text such as "Due now", "by 18:00" or "today".
 */
export function label(due: Due, now: ClockMinutes): string {
  if (tier(due, now) === "now") return "Due now"
  if (due._tag === "By") return `by ${Clock.format(due.time)}`
  if (due._tag === "Loose") return due.text
  return "Due now"
}
