import { z } from "zod"

import type { Case, CaseId, TeamKey } from "@/domain/case"
import * as Due from "@/domain/due"

// The backend routes tickets to operational teams; the board seats people in Arbio's three departments.
// This is the one place the two vocabularies meet.
const DEPARTMENT: Record<string, TeamKey> = {
  maintenance: "pm",
  cleaning: "pm",
  local_operations: "pm",
  guest_experience: "gx",
  guest_communication: "gc",
}

export const liveCaseSchema = z.object({
  id: z.string().min(1),
  status: z.enum(["open", "escalated", "call_dropped", "resolved"]),
  title: z.string(),
  flat: z.string(),
  city: z.enum(["Berlin", "Vienna"]).catch("Berlin"),
  holder: z.enum(["ai", "person"]),
  urgency: z.enum(["Urgent", "High", "Medium", "Low"]),
  due: z.string(),
  owner: z.object({ team: z.string(), label: z.string() }).nullable(),
  summary: z.string(),
  next_action: z.string(),
  action_label: z.string().nullable(),
  ticket: z
    .object({ id: z.string(), priority: z.string(), status: z.string() })
    .nullable(),
  guest: z.object({
    name: z.string(),
    first: z.string(),
    channel: z.string(),
    language: z.string(),
    stay: z.string(),
    stay_state: z.string(),
    paid: z.string(),
    party: z.string(),
  }),
  history: z.array(
    z.object({
      at: z.string(),
      who: z.string(),
      kind: z.enum(["guest", "auto", "staff", "event"]),
      text: z.string(),
    })
  ),
  troubleshooting: z.array(
    z.object({ step: z.string(), outcome: z.string(), notes: z.string() })
  ),
  rule: z.string().nullable(),
  playbook: z.object({ id: z.string(), version: z.number() }).nullable(),
  suggested_reply: z.string().nullable(),
})

/** A case as the backend's staff read model sends it. */
export type LiveCase = z.infer<typeof liveCaseSchema>

const feed = z.object({ ok: z.literal(true), cases: z.array(liveCaseSchema) })

/**
 * Translate a backend case into the board's own `Case`, so every screen keeps working with one model.
 *
 * @param live - The case as `/api/cases` returns it.
 * @returns The case the board, the case screen and the lanes understand.
 */
export function toCase(live: LiveCase): Case {
  const team = DEPARTMENT[live.owner?.team ?? ""] ?? "gc"
  const tried = live.troubleshooting.map(
    (t) => `${t.step}: ${t.outcome}${t.notes ? ` (${t.notes})` : ""}`
  )
  const ticketFacts: ReadonlyArray<readonly [string, string]> = live.ticket
    ? [
        [
          "Ticket",
          `${live.ticket.id} · ${live.ticket.status.replace("_", " ")}`,
        ],
        ["Owner", live.owner?.label ?? "Unassigned"],
        ["Priority", live.ticket.priority],
      ]
    : []
  return {
    // SAFETY: live ids ("case_…") come from the backend and cannot collide with the snapshot's "S01" ids.
    id: live.id as CaseId,
    title: live.title,
    flat: live.flat,
    city: live.city,
    urgency: live.urgency,
    due: Due.parse(live.due),
    holder: live.holder,
    foundBy: "guest",
    team,
    summary: live.summary,
    next:
      live.holder === "ai"
        ? { _tag: "Automatic", label: live.next_action }
        : {
            _tag: "Decision",
            main: {
              label: live.next_action,
              short: live.action_label ?? live.next_action,
            },
            alt: null,
            sentence: `${live.next_action}. What the guest already tried is listed below, so nobody has to ask again.`,
            call: null,
            aftermath: null,
          },
    // One open task for the owning team is what puts the case in that team's "Needs you" and everyone else's "Waiting".
    tasks:
      live.holder === "person"
        ? [
            {
              id: null,
              team,
              text: live.next_action,
              state: "open",
              by: null,
              handledByAi: false,
              ruleId: null,
            },
          ]
        : [],
    attempts: live.troubleshooting.map((t) => ({
      text: t.step,
      note: t.outcome,
      state: "done",
    })),
    shared: null,
    guests: [
      {
        name: live.guest.name,
        first: live.guest.first,
        channel: live.guest.channel,
        replyVia: "email",
        language: live.guest.language,
        stay: live.guest.stay,
        stayState: live.guest.stay_state,
        paid: live.guest.paid,
        party: live.guest.party,
        note: null,
        waited: null,
      },
    ],
    // The agent's own notes ("Identified the request as …") were never sent to the guest, so they show as events, not replies.
    messages: live.history.map((message) =>
      message.who === "AI agent" && message.kind === "auto"
        ? { ...message, who: "", kind: "event" as const }
        : { ...message, who: message.who === "AI agent" ? "Arbio Support" : message.who },
    ),
    relatedIds: [],
    changes: [],
    evidence: [],
    facts: ticketFacts,
    reasoning: {
      why:
        live.holder === "ai"
          ? "Arbio Support is following the reviewed playbook step by step."
          : "The reviewed playbook ran out of safe steps with the guest.",
      steps: tried,
      rule: live.rule,
      sources: live.playbook
        ? [`${live.playbook.id} v${live.playbook.version}`]
        : [],
    },
    draft: live.suggested_reply,
  }
}

/**
 * Read the body of `/api/cases`.
 *
 * @param body - The parsed JSON of the response.
 * @returns The unresolved cases as board cases.
 * @throws When the body does not have the agreed shape.
 */
export function parseCases(body: unknown): ReadonlyArray<Case> {
  const parsed = feed.safeParse(body)
  if (!parsed.success) throw new Error("Case feed returned invalid data")
  return parsed.data.cases.map(toCase)
}

/** Load every unresolved live case: active conversations and tickets waiting for a team. */
export async function loadCases(
  signal?: AbortSignal
): Promise<ReadonlyArray<Case>> {
  const response = await fetch("/api/cases", {
    signal: signal ?? null,
    headers: { Accept: "application/json" },
  })
  if (!response.ok) throw new Error(`Case feed returned ${response.status}`)
  return parseCases(await response.json())
}

/**
 * Move a live case's ticket one step forward as the signed-in person: take it, then mark it resolved.
 *
 * @param id - The live case.
 * @param by - Who is doing it, as shown on the ticket.
 */
export async function advanceCase(id: string, by: string): Promise<void> {
  const response = await fetch(`/api/cases/${encodeURIComponent(id)}/advance`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ by }),
  })
  if (!response.ok) throw new Error(`Case action returned ${response.status}`)
}
