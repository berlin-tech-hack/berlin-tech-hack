/** Minutes since midnight on the snapshot day. */
export type ClockMinutes = number & { readonly __brand: "ClockMinutes" }

const CLOCK = /(\d{1,2}):(\d{2})/

/**
 * Find the first clock time in a piece of text, such as "before 18:00" or "Sat 28 Nov · 10:00".
 *
 * @param text - Text that may contain an HH:MM time.
 * @returns The time as minutes since midnight, or null when the text has none.
 */
export function find(text: string): ClockMinutes | null {
  const match = CLOCK.exec(text)
  if (!match) return null
  const hours = Number(match[1])
  const minutes = Number(match[2])
  if (hours > 23 || minutes > 59) return null
  // SAFETY: the range was checked above, and this is the only place a ClockMinutes is made.
  return (hours * 60 + minutes) as ClockMinutes
}

/**
 * Render a clock time as HH:MM.
 *
 * @param time - Minutes since midnight.
 * @returns The time as text, for example "10:20".
 */
export function format(time: ClockMinutes): string {
  return `${String(Math.floor(time / 60)).padStart(2, "0")}:${String(time % 60).padStart(2, "0")}`
}
