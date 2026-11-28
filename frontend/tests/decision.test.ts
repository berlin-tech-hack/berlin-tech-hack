import { describe, expect, it } from "vitest"
import { effects, tasksAfter } from "../src/domain/decision"
import { caseOf } from "./fixture"

const heating = caseOf("S01")
const aftermath = heating.next._tag === "Decision" ? heating.next.aftermath : null

describe("deciding the heating case", () => {
  it("fills the agreed time into what happens next", () => {
    if (!aftermath) throw new Error("the heating case has no aftermath")
    const result = effects(aftermath, { way: "main", time: "16:00" })
    expect(result.activity).toBe("Called Haustechnik Kowalczyk. Visit today at 16:00.")
    expect(result.task).toBe("Check the heating works after the 16:00 visit")
    expect(result.status).toBe("Waiting on the technician")
  })

  it("drops the words around a time nobody entered", () => {
    if (!aftermath) throw new Error("the heating case has no aftermath")
    expect(effects(aftermath, { way: "main", time: null }).activity).toBe("Called Haustechnik Kowalczyk. Visit today.")
  })

  it("ticks the task it completes and adds the follow-up", () => {
    const before = tasksAfter(heating, null)
    const after = tasksAfter(heating, { way: "alt", time: null })
    expect(after).toHaveLength(before.length + 1)
    expect(after.find((t) => t.text === "Book the heating technician")).toMatchObject({ state: "done", by: "you, just now" })
    expect(after.at(-1)).toMatchObject({ team: "pm", state: "open", text: "Check the heating works after Monday's visit" })
  })

  it("leaves the tasks alone on a case with no follow-up", () => {
    const lock = caseOf("S02")
    expect(tasksAfter(lock, { way: "main", time: null })).toEqual(lock.tasks)
  })
})
