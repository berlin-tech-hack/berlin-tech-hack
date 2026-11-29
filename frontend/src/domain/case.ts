import type { Due } from "./due"

/** Identifies one case, for example "S01". */
export type CaseId = string & { readonly __brand: "CaseId" }

/** The three Arbio teams that work on cases. */
export type TeamKey = "gc" | "pm" | "gx"

/** The cities Arbio runs flats in. Property Management is one local team per city. */
export type City = "Berlin" | "Vienna"

/** Arbio's urgency levels, most urgent first. */
export type Urgency = "Urgent" | "High" | "Medium" | "Low"

/** One piece of work on a case, owned by a team. */
export type Task = {
  /** The backend's id for the task, or null when the backend does not keep it, so it cannot be ticked there. */
  readonly id: string | null
  readonly team: TeamKey
  readonly text: string
  readonly state: "open" | "done"
  /** Who did or will do it, as written in the data: "Lena, 09:04", "AI drafts". */
  readonly by: string | null
  /** Open tasks the AI handles do not make a case "need" the team. */
  readonly handledByAi: boolean
  /** The rule that added the task, or null when a person or the scenario did. */
  readonly ruleId: string | null
}

/** Something a rule or a detector changed on a case by itself, and why. */
export type RuleChange = {
  readonly at: string
  readonly ruleId: string
  readonly text: string
  /** The replayed event that caused it, counted from 1, or null when the detectors found it. */
  readonly step: number | null
}

/** What a data detector found, as the numbers and times its query returned. */
export type Evidence = {
  readonly ruleId: string
  readonly title: string
  readonly facts: ReadonlyArray<readonly [label: string, value: string]>
}

/** One message or event in a case's history. */
export type Message = {
  readonly at: string
  readonly who: string
  readonly kind: "guest" | "auto" | "staff" | "event"
  readonly text: string
}

/** A guest on a case, with the booking facts staff look up. */
export type Guest = {
  readonly name: string
  readonly first: string
  readonly channel: string
  /** Where a reply to this guest is sent, for example "Booking.com". */
  readonly replyVia: string
  readonly language: string
  readonly stay: string
  readonly stayState: string
  readonly paid: string
  readonly party: string
  readonly note: string | null
  /** How long the guest's last message has gone without a person answering. */
  readonly waited: string | null
}

/** A phone call the person has to make themselves, with what to say. */
export type Call = {
  readonly name: string
  readonly phone: string
  readonly speaks: string
  readonly say: ReadonlyArray<string>
}

/** What a decision sets in motion. "{time}" in the texts stands for the time agreed on the call. */
export type Outcome = {
  readonly activity: string
  readonly task: string
  readonly reply: string
}

/** What changes on a case once its decision is taken. */
export type Aftermath = {
  readonly status: string
  /** The text of the task the decision completes. */
  readonly completes: string
  /** The team that gets the follow-up task. */
  readonly team: TeamKey
  readonly main: Outcome
  readonly alt: Outcome
}

/** One way to decide a case. */
export type Way = {
  readonly label: string
  readonly short: string
}

/** The step a case is waiting for. */
export type NextStep =
  | { readonly _tag: "Automatic"; readonly label: string }
  | {
      readonly _tag: "Decision"
      readonly main: Way
      readonly alt: Way | null
      /** The one sentence that makes it a decision. */
      readonly sentence: string
      readonly call: Call | null
      readonly aftermath: Aftermath | null
    }

/** Something the automatic reply or the AI already tried. */
export type Attempt = {
  readonly text: string
  readonly note: string
  readonly state: "done" | "stuck"
}

/** One cause that reaches several flats. */
export type SharedCause = {
  readonly cause: string
  readonly flats: ReadonlyArray<string>
}

/** Why the AI suggests the next step. */
export type Reasoning = {
  readonly why: string
  readonly steps: ReadonlyArray<string>
  readonly rule: string | null
  readonly sources: ReadonlyArray<string>
}

/** A guest problem being worked on. */
export type Case = {
  readonly id: CaseId
  readonly title: string
  readonly flat: string
  readonly city: City
  readonly urgency: Urgency
  readonly due: Due
  /** Whose move it is before any team's view is applied. */
  readonly holder: "person" | "ai"
  readonly foundBy: "guest" | "data"
  readonly team: TeamKey
  readonly summary: string
  readonly next: NextStep
  readonly tasks: ReadonlyArray<Task>
  readonly attempts: ReadonlyArray<Attempt>
  readonly shared: SharedCause | null
  readonly guests: ReadonlyArray<Guest>
  /** Oldest first. */
  readonly messages: ReadonlyArray<Message>
  readonly relatedIds: ReadonlyArray<CaseId>
  readonly facts: ReadonlyArray<readonly [label: string, value: string]>
  readonly reasoning: Reasoning
  readonly draft: string | null
  /** Oldest first. */
  readonly changes: ReadonlyArray<RuleChange>
  readonly evidence: ReadonlyArray<Evidence>
}

const RANK: Record<Urgency, number> = { Urgent: 0, High: 1, Medium: 2, Low: 3 }

/**
 * Order cases the way a column shows them: most urgent first, otherwise as given.
 *
 * @param cases - The cases of one column.
 * @returns A new list, most urgent first.
 */
export function byUrgency(cases: ReadonlyArray<Case>): ReadonlyArray<Case> {
  return [...cases].sort((a, b) => RANK[a.urgency] - RANK[b.urgency])
}

/**
 * Name the guests of a case for a heading.
 *
 * @param c - The case.
 * @returns "Anna Zielińska", or "Markus Vogel and Emma Lang" for two guests.
 */
export function guestNames(c: Case): string {
  return c.guests.map((g) => g.name).join(" and ")
}

/**
 * Find each guest's latest own message, the words a reply has to answer.
 *
 * @param c - The case.
 * @returns One entry per guest who has written, in guest order.
 */
export function lastWords(c: Case): ReadonlyArray<{ readonly guest: Guest; readonly message: Message }> {
  return c.guests.flatMap((guest) => {
    const message = c.messages.findLast((m) => m.kind === "guest" && m.who === guest.first)
    return message ? [{ guest, message }] : []
  })
}
