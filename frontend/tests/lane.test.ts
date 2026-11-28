import { describe, expect, it } from "vitest"
import { laneFor, waitingOn, type Lane } from "../src/domain/lane"
import { caseOf, seatOf, snapshot } from "./fixture"

const board = (seatId: string) => {
  const columns: Record<Lane, string[]> = { needs_you: [], ai: [], waiting: [] }
  for (const c of snapshot.cases) columns[laneFor(c, seatOf(seatId), null)].push(c.id)
  return columns
}

describe("the board, seen from each desk", () => {
  it("gives Guest Communication its own replies and shows the rest as waiting", () => {
    expect(board("lena")).toEqual({
      needs_you: ["S06", "S05", "S07", "S04", "S09", "S13"],
      ai: ["S14"],
      waiting: ["S01", "S02", "S08", "S03", "S11", "S12", "S10"],
    })
  })

  it("gives Property Management only its own city", () => {
    expect(board("jonas").needs_you).toEqual(["S01", "S02", "S03", "S05", "S09"])
    expect(board("katharina").needs_you).toEqual(["S11", "S06", "S10"])
  })

  it("gives Guest Experience the cases waiting for an approval", () => {
    expect(board("priya").needs_you).toEqual(["S01", "S08", "S03", "S11", "S12"])
  })

  it("never hides a case from any desk", () => {
    for (const seatId of ["lena", "jonas", "katharina", "priya"]) {
      const columns = board(seatId)
      expect(columns.needs_you.length + columns.ai.length + columns.waiting.length).toBe(14)
    }
  })

  it("moves a decided case out of 'Needs you' for everyone", () => {
    const heating = caseOf("S01")
    expect(laneFor(heating, seatOf("jonas"), null)).toBe("needs_you")
    expect(laneFor(heating, seatOf("jonas"), { way: "main", time: "16:00" })).toBe("waiting")
    expect(laneFor(caseOf("S02"), seatOf("jonas"), { way: "main", time: null })).toBe("ai")
  })
})

describe("who a waiting case waits on", () => {
  it("names the other teams, never the viewer's own", () => {
    expect(waitingOn(caseOf("S02"), seatOf("lena"), snapshot.teams)).toBe("Waiting on Property Management")
  })

  it("names the other city's Property Management team", () => {
    expect(waitingOn(caseOf("S10"), seatOf("jonas"), snapshot.teams)).toContain("Property Management Vienna")
  })

  it("counts the teams when there are more than two", () => {
    expect(waitingOn(caseOf("S01"), seatOf("katharina"), snapshot.teams)).toBe("Waiting on 3 teams")
  })
})
