import { describe, expect, it } from "vitest"
import raw from "../src/data/snapshot.json"
import * as Snapshot from "../src/domain/snapshot"

describe("the snapshot file", () => {
  it("parses into fourteen cases at 10:00", () => {
    const result = Snapshot.parse(raw)
    expect(result._tag).toBe("ok")
    if (result._tag !== "ok") return
    expect(result.value.cases).toHaveLength(14)
    expect(result.value.now).toBe(600)
    expect(result.value.day).toBe("Sat 28 Nov")
    expect(result.value.events).toHaveLength(9)
  })

  it("turns the heating case into a decision with a call", () => {
    const result = Snapshot.parse(raw)
    if (result._tag !== "ok") throw result.error
    const heating = result.value.cases.find((c) => c.id === "S01")
    expect(heating?.next._tag).toBe("Decision")
    if (heating?.next._tag !== "Decision") return
    expect(heating.next.main.short).toBe("Call the technician today")
    expect(heating.next.call?.name).toBe("Haustechnik Kowalczyk")
    expect(heating.due).toEqual({ _tag: "Now" })
  })

  it("says what is wrong with a file of the wrong shape", () => {
    const result = Snapshot.parse({ now: "Sat 28 Nov · 10:00", cases: [] })
    expect(result._tag).toBe("err")
    if (result._tag !== "err") return
    expect(result.error._tag).toBe("InvalidSnapshot")
    expect(result.error.issues.length).toBeGreaterThan(0)
  })

  it("rejects an event for a case that is not in the file", () => {
    const broken = { ...raw, upcoming: [{ t: "11:00", case: "S99", text: "Nobody: hello" }] }
    const result = Snapshot.parse(broken)
    expect(result._tag).toBe("err")
    if (result._tag !== "err") return
    expect(result.error.issues).toEqual(["event at 11:00 is for unknown case S99"])
  })
})
