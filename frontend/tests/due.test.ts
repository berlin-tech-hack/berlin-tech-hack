import { describe, expect, it } from "vitest"
import * as Clock from "../src/domain/clock"
import * as Due from "../src/domain/due"

const at = (text: string) => {
  const time = Clock.find(text)
  if (time === null) throw new Error(`no time in ${text}`)
  return time
}

describe("deadlines", () => {
  it("reads the three ways the data writes a deadline", () => {
    expect(Due.parse("now")).toEqual({ _tag: "Now" })
    expect(Due.parse("before 18:00")).toEqual({ _tag: "By", time: 1080 })
    expect(Due.parse("within 24 h")).toEqual({ _tag: "Loose", text: "within 24 h" })
  })

  it("is grey until two hours before, then black, then the pill", () => {
    const due = Due.parse("before 18:00")
    expect(Due.tier(due, at("10:00"))).toBe("later")
    expect(Due.tier(due, at("16:00"))).toBe("close")
    expect(Due.tier(due, at("18:00"))).toBe("now")
  })

  it("never raises a deadline without a time", () => {
    expect(Due.tier(Due.parse("today"), at("23:00"))).toBe("later")
  })

  it("words a deadline for a card", () => {
    expect(Due.label(Due.parse("before 11:00"), at("10:00"))).toBe("by 11:00")
    expect(Due.label(Due.parse("before 11:00"), at("11:30"))).toBe("Due now")
    expect(Due.label(Due.parse("today"), at("10:00"))).toBe("today")
  })
})
