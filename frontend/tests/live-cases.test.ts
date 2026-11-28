import { describe, expect, it } from "vitest"

import { parseCases } from "../src/api/cases"
import { laneFor } from "../src/domain/lane"
import { SEATS } from "../src/domain/seat"

const guest = {
  name: "Anna Weber",
  first: "Anna",
  channel: "Bookingcom",
  language: "English",
  stay: "27–30 Nov",
  stay_state: "checked in",
  paid: "paid",
  party: "2 guests",
}
const base = {
  title: "Wi-Fi connectivity: guest on the phone",
  flat: "Lindenhof Studio 11",
  city: "Berlin",
  urgency: "Medium",
  summary: "The voice agent is working through the playbook.",
  guest,
  history: [
    {
      at: "10:02",
      who: "AI agent",
      kind: "auto",
      text: "Confirm scope: all devices",
    },
  ],
  troubleshooting: [
    { step: "Confirm scope", outcome: "all devices", notes: "" },
  ],
  playbook: {
    id: "wifi_connectivity_v1",
    version: 1,
    title: "Wi-Fi connectivity",
  },
}
const onCall = {
  ...base,
  id: "case_open",
  status: "open",
  holder: "ai",
  due: "live call",
  owner: null,
  next_action: "On the call with Anna: step 2 of 4",
  ticket: null,
  rule: null,
  suggested_reply: null,
}
const escalated = {
  ...base,
  id: "case_esc",
  status: "escalated",
  holder: "person",
  due: "today",
  owner: { team: "maintenance", label: "Maintenance" },
  next_action: "Take the Maintenance ticket and give Anna an ETA",
  ticket: {
    id: "tkt_1",
    team: "maintenance",
    priority: "normal",
    status: "open",
    title: "Wi-Fi",
  },
  rule: "wifi_connectivity_v1: retest_connection = unresolved → escalate",
  suggested_reply: "Hi Anna, …",
}
const [open, ticket] = parseCases({ ok: true, cases: [onCall, escalated] })
const seat = (id: string) => SEATS.find((s) => s.id === id)!

describe("live cases on the board", () => {
  it("keeps a call the AI is on in the AI lane for every desk", () => {
    expect(SEATS.map((s) => laneFor(open!, s, null))).toEqual([
      "ai",
      "ai",
      "ai",
      "ai",
    ])
  })

  it("puts an escalated ticket in front of the owning team in its city, and in 'waiting' for everyone else", () => {
    expect(laneFor(ticket!, seat("jonas"), null)).toBe("needs_you")
    expect(laneFor(ticket!, seat("katharina"), null)).toBe("waiting")
    expect(laneFor(ticket!, seat("lena"), null)).toBe("waiting")
  })

  it("carries the troubleshooting, the rule and the draft so nobody asks the guest twice", () => {
    expect(ticket!.reasoning.steps).toEqual(["Confirm scope: all devices"])
    expect(ticket!.reasoning.rule).toContain("unresolved → escalate")
    expect(ticket!.facts).toContainEqual(["Owner", "Maintenance"])
    expect(ticket!.draft).toBe("Hi Anna, …")
  })

  it("rejects a feed that is not the agreed shape", () => {
    expect(() => parseCases({ ok: true, cases: [{ id: "x" }] })).toThrow()
  })
})
