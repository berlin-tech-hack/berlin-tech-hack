import { describe, expect, it } from "vitest"

import { mergeHandled } from "../src/api/handled"

describe("mergeHandled", () => {
  it("puts live resolved calls first and removes exact duplicates", () => {
    const old = { at: "09:00", text: "Wi-Fi solved", flat: "Studio 1" }
    const live = { at: "10:30", text: "Access solved", flat: "Studio 2" }

    expect(mergeHandled([old], [live, old])).toEqual([live, old])
  })
})
