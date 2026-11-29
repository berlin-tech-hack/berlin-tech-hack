import type { Case, TeamKey } from "./case"
import type { Decision } from "./decision"
import type { Seat } from "./seat"

/** The board's columns: whose move a case is, seen from one seat. */
export type Lane = "needs_you" | "ai" | "waiting"

/** The lanes in board order. */
export const LANES = ["needs_you", "ai", "waiting"] as const satisfies ReadonlyArray<Lane>

/** The team's words for the lanes and the done column. */
export const LANE_NAMES: Record<Lane | "done", string> = {
  needs_you: "Needs you",
  ai: "In progress",
  waiting: "Waiting on others",
  done: "Done today",
}

// Property Management is two local teams, so a seat with a city never owns the other city's cases.
function elsewhere(c: Case, seat: Seat): boolean {
  return seat.city !== null && c.city !== seat.city
}

function needs(c: Case, seat: Seat): boolean {
  if (elsewhere(c, seat)) return false
  const hasOpenTask = c.tasks.some((t) => t.team === seat.team && t.state === "open" && !t.handledByAi)
  return hasOpenTask || (c.team === seat.team && c.holder === "person")
}

/**
 * Place a case in a column for the person looking at the board.
 *
 * @param c - The case.
 * @param seat - Who is signed in.
 * @param decision - The decision already taken on the case, or null.
 * @returns The lane the case belongs in.
 */
export function laneFor(c: Case, seat: Seat, decision: Decision | null): Lane {
  // Once decided, the case is out of everyone's hands until the outcome comes back.
  if (decision) return c.next._tag === "Decision" && c.next.aftermath ? "waiting" : "ai"
  if (needs(c, seat)) return "needs_you"
  return c.holder === "ai" ? "ai" : "waiting"
}

/**
 * Say who a case is waiting on, from one seat. This is the only place a team name shows on a card.
 *
 * @param c - The case.
 * @param seat - Who is signed in.
 * @param teams - The teams' full names.
 * @returns "Property Management, Guest Experience", or null when no open task names a team.
 *   The column already says "Waiting on others", so the card names only the teams.
 */
export function waitingOn(c: Case, seat: Seat, teams: Record<TeamKey, string>): string | null {
  const away = elsewhere(c, seat)
  const names = c.tasks
    .filter((t) => t.state !== "done" && (away || t.team !== seat.team))
    .map((t) => teams[t.team] + (away && t.team === seat.team ? ` ${c.city}` : ""))
  const unique = [...new Set(names)]
  if (unique.length === 0) return null
  return unique.length > 2 ? `${unique.length} teams` : unique.join(", ")
}
