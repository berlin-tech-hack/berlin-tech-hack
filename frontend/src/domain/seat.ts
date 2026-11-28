import type { City, TeamKey } from "./case"

/** Who is signed in: a person on a team, and for Property Management their city. */
export type Seat = {
  readonly id: string
  readonly person: string
  readonly team: TeamKey
  readonly city: City | null
}

/** The four desks the demo can sit at. In the product this is the login. */
export const SEATS = [
  { id: "lena", person: "Lena Hartmann", team: "gc", city: null },
  { id: "jonas", person: "Jonas Albrecht", team: "pm", city: "Berlin" },
  { id: "katharina", person: "Katharina Gruber", team: "pm", city: "Vienna" },
  { id: "priya", person: "Priya Menon", team: "gx", city: null },
] as const satisfies ReadonlyArray<Seat>

/**
 * Give a seat's two-letter initials for the account badge.
 *
 * @param seat - The seat.
 * @returns Initials such as "LH".
 */
export function initials(seat: Seat): string {
  return seat.person
    .split(" ")
    .map((part) => part[0] ?? "")
    .join("")
    .slice(0, 2)
}
