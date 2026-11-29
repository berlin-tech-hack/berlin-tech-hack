import { z } from "zod"
import type { Case, CaseId, TeamKey } from "./case"
import * as Clock from "./clock"
import type { ClockMinutes } from "./clock"
import type { DayEvent } from "./day"
import * as Due from "./due"
import { err, ok, type Result } from "./result"

/** Work the AI finished without a person. */
export type Handled = {
  readonly id: CaseId | null
  readonly at: string
  readonly text: string
  readonly flat: string
  /** Full details exist for real completed cases; bundled fallback rows predate the conversation log. */
  readonly case: Case | null
}

/** Something the AI is keeping an eye on that has not gone wrong yet. */
export type Watch = {
  readonly title: string
  readonly rule: string
}

/** Everything the app shows: the cases at the snapshot moment and what the day still brings. */
export type Snapshot = {
  readonly now: ClockMinutes
  readonly day: string
  readonly teams: Record<TeamKey, string>
  readonly cases: ReadonlyArray<Case>
  readonly handled: ReadonlyArray<Handled>
  readonly watching: ReadonlyArray<Watch>
  readonly events: ReadonlyArray<DayEvent>
}

/** The snapshot file does not have the shape the app needs. */
export class InvalidSnapshot extends Error {
  readonly _tag = "InvalidSnapshot" as const

  /** Where the file is wrong, one line per problem. */
  readonly issues: ReadonlyArray<string>

  /**
   * @param issues - Where the file is wrong, one line per problem.
   */
  constructor(issues: ReadonlyArray<string>) {
    super(`The snapshot is not valid: ${issues.slice(0, 3).join("; ")}`)
    this.issues = issues
  }
}

// SAFETY: TypeScript cannot express the brand. Ids only become CaseId here, after the file's shape is checked,
// and parse() below rejects any id that does not belong to a case in the same file.
const caseId = z.string().min(1).transform((id) => id as CaseId)
const team = z.enum(["gc", "pm", "gx"])
const blankAsNull = z.string().transform((text) => (text.trim() === "" ? null : text))

const outcome = z.object({ act: z.string(), task: z.string(), reply: z.string() }).transform((o) => ({
  activity: o.act,
  task: o.task,
  reply: o.reply,
}))

const next = z
  .object({
    label: z.string(),
    why: z.string(),
    needs: z.enum(["click", "auto"]),
    short: z.string().optional(),
    alt: z.string().optional(),
    altShort: z.string().optional(),
    line: z.string().optional(),
    call: z.object({ name: z.string(), phone: z.string(), speaks: z.string(), say: z.array(z.string()) }).optional(),
    after: z.object({ status: z.string(), ticks: z.string(), team, main: outcome, alt: outcome }).optional(),
  })
  .transform((n): { readonly step: Case["next"]; readonly why: string } => ({
    why: n.why,
    step:
      n.needs === "auto"
        ? { _tag: "Automatic", label: n.label }
        : {
            _tag: "Decision",
            main: { label: n.label, short: n.short ?? n.label },
            alt: n.alt ? { label: n.alt, short: n.altShort ?? n.alt } : null,
            sentence: n.line ?? n.why,
            call: n.call ?? null,
            aftermath: n.after
              ? { status: n.after.status, completes: n.after.ticks, team: n.after.team, main: n.after.main, alt: n.after.alt }
              : null,
          },
  }))

const guest = z
  .object({
    name: z.string(),
    first: z.string(),
    channel: z.string(),
    via: z.string(),
    lang: z.string(),
    stay: z.string(),
    state: z.string(),
    paid: z.string(),
    party: z.string(),
    note: blankAsNull,
    wait: blankAsNull,
  })
  .transform((g) => ({
    name: g.name,
    first: g.first,
    channel: g.channel,
    replyVia: g.via,
    language: g.lang,
    stay: g.stay,
    stayState: g.state,
    paid: g.paid,
    party: g.party,
    note: g.note,
    waited: g.wait,
  }))

const task = z
  .object({
    id: z.string().optional(),
    team,
    text: z.string(),
    state: z.enum(["open", "done"]),
    by: z.string().optional(),
    rule_id: z.string().nullable().optional(),
  })
  .transform((t) => ({
    id: t.id ?? null,
    team: t.team,
    text: t.text,
    state: t.state,
    by: t.by ?? null,
    handledByAi: /^AI/.test(t.by ?? ""),
    ruleId: t.rule_id ?? null,
  }))

const fact = z.tuple([z.string(), z.string()])

const rawCase = z
  .object({
    id: caseId,
    title: z.string(),
    flat: z.string(),
    city: z.enum(["Berlin", "Vienna"]),
    urgency: z.enum(["Urgent", "High", "Medium", "Low"]),
    due: z.string(),
    state: z.enum(["needs_you", "ai"]),
    found: z.enum(["guest", "data"]),
    team,
    summary: z.string(),
    next,
    tasks: z.array(task),
    plan: z.array(z.object({ text: z.string(), note: z.string(), state: z.enum(["done", "stuck"]) })).optional(),
    shared: z.object({ cause: z.string(), flats: z.array(z.string()) }).optional(),
    facts: z.array(fact),
    steps: z.array(z.string()),
    rule: z.string().optional(),
    sources: z.array(z.string()),
    draft: blankAsNull,
    // Only the backend's board sends these; the bundled file has neither.
    changes: z
      .array(z.object({ at: z.string(), rule_id: z.string(), text: z.string(), step: z.number().int().nullable() }))
      .optional(),
    evidence: z.array(z.object({ rule_id: z.string(), title: z.string(), facts: z.array(fact) })).optional(),
    real: z.object({
      guests: z.array(guest),
      msgs: z.array(z.object({ t: z.string(), who: z.string(), kind: z.enum(["guest", "auto", "staff"]), text: z.string() })),
      related: z.array(caseId),
    }),
  })
  .transform((c): Case => {
    return {
      id: c.id,
      title: c.title,
      flat: c.flat,
      city: c.city,
      urgency: c.urgency,
      due: Due.parse(c.due),
      holder: c.state === "ai" ? "ai" : "person",
      foundBy: c.found,
      team: c.team,
      summary: c.summary,
      next: c.next.step,
      tasks: c.tasks,
      attempts: c.plan ?? [],
      shared: c.shared ?? null,
      guests: c.real.guests,
      messages: c.real.msgs.map((m) => ({ at: m.t, who: m.who, kind: m.kind, text: m.text })),
      relatedIds: c.real.related,
      facts: c.facts,
      reasoning: { why: c.next.why, steps: c.steps, rule: c.rule ?? null, sources: c.sources },
      draft: c.draft,
      changes: (c.changes ?? []).map((ch) => ({ at: ch.at, ruleId: ch.rule_id, text: ch.text, step: ch.step })),
      evidence: (c.evidence ?? []).map((e) => ({ ruleId: e.rule_id, title: e.title, facts: e.facts })),
    }
  })

const file = z.object({
  now: z.string(),
  teams: z.object({ gc: z.string(), pm: z.string(), gx: z.string() }),
  cases: z.array(rawCase).min(1),
  handled: z.array(z.object({ t: z.string(), text: z.string(), flat: z.string(), case: caseId.optional() })),
  watching: z.array(z.object({ title: z.string(), rule: z.string() })),
  upcoming: z.array(z.object({ t: z.string(), case: caseId, text: z.string() })),
})

/**
 * Turn the snapshot file into the values the app works with.
 *
 * @param input - The parsed JSON of the snapshot file.
 * @returns The snapshot, or `InvalidSnapshot` listing what is wrong with the file.
 */
export function parse(input: unknown): Result<Snapshot, InvalidSnapshot> {
  const parsed = file.safeParse(input)
  if (!parsed.success) {
    return err(new InvalidSnapshot(parsed.error.issues.map((i) => `${i.path.join(".")}: ${i.message}`)))
  }
  const data = parsed.data
  const now = Clock.find(data.now)
  if (now === null) return err(new InvalidSnapshot([`now: "${data.now}" has no clock time`]))

  const known = new Set<string>(data.cases.map((c) => c.id))
  const dangling = [
    ...data.cases.flatMap((c) => c.relatedIds.filter((id) => !known.has(id)).map((id) => `${c.id} is related to unknown case ${id}`)),
    ...data.upcoming.filter((e) => !known.has(e.case)).map((e) => `event at ${e.t} is for unknown case ${e.case}`),
    ...data.handled.filter((h) => h.case && !known.has(h.case)).map((h) => `handled "${h.text}" is for unknown case ${h.case}`),
  ]
  if (dangling.length > 0) return err(new InvalidSnapshot(dangling))

  return ok({
    now,
    day: data.now.split("·")[0]?.trim() ?? data.now,
    teams: data.teams,
    cases: data.cases,
    handled: data.handled.map((h) => ({ id: h.case ?? null, at: h.t, text: h.text, flat: h.flat, case: null })),
    watching: data.watching,
    events: data.upcoming.map((e) => ({ at: e.t, caseId: e.case, text: e.text })),
  })
}
