import { describe, expect, it } from "vitest"
import { lastWords } from "../src/domain/case"
import { clockAfter, withEvents } from "../src/domain/day"
import { caseOf, snapshot } from "./fixture"

describe("replaying the day", () => {
  it("keeps the snapshot time until something happens", () => {
    expect(clockAfter(snapshot.now, snapshot.events, 0)).toBe(600)
    expect(clockAfter(snapshot.now, snapshot.events, 1)).toBe(620)
  })

  it("adds a guest's new message as their own words", () => {
    const heating = withEvents(caseOf("S01"), snapshot.events, 1)
    expect(heating.messages.at(-1)).toEqual({ at: "10:20", who: "Anna", kind: "guest", text: "Any news? It is getting colder." })
    expect(lastWords(heating)[0]?.message.at).toBe("10:20")
  })

  it("adds anything else as an event, not as a guest message", () => {
    const heating = withEvents(caseOf("S01"), snapshot.events, 5)
    expect(heating.messages.at(-1)).toMatchObject({ who: "Kowalczyk", kind: "event" })
  })

  it("leaves cases without events untouched", () => {
    const dog = caseOf("S13")
    expect(withEvents(dog, snapshot.events, snapshot.events.length)).toBe(dog)
  })
})
