import raw from "../src/data/snapshot.json"
import type { Case } from "../src/domain/case"
import { SEATS, type Seat } from "../src/domain/seat"
import * as Snapshot from "../src/domain/snapshot"

const parsed = Snapshot.parse(raw)
if (parsed._tag !== "ok") throw parsed.error

/** The real snapshot the app ships with, so tests exercise the same data the screens show. */
export const snapshot = parsed.value

/**
 * Look a case up by its id in the shipped snapshot.
 *
 * @param id - The id as written in the data, for example "S01".
 * @returns The case.
 * @throws When the snapshot has no such case, which is a defect in the test.
 */
export function caseOf(id: string): Case {
  const found = snapshot.cases.find((c) => c.id === id)
  if (!found) throw new Error(`no case ${id} in the snapshot`)
  return found
}

/**
 * Look a demo seat up by its id.
 *
 * @param id - The seat id, for example "lena".
 * @returns The seat.
 * @throws When there is no such seat, which is a defect in the test.
 */
export function seatOf(id: string): Seat {
  const found = SEATS.find((s) => s.id === id)
  if (!found) throw new Error(`no seat ${id}`)
  return found
}
