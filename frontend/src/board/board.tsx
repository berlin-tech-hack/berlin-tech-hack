import { useState, type ReactNode } from "react"

import { byUrgency, type Case, type CaseId, type TeamKey } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import type { Decision } from "@/domain/decision"
import { LANE_NAMES, LANES, laneFor, waitingOn, type Lane } from "@/domain/lane"
import type { Seat } from "@/domain/seat"
import type { Handled, Watch } from "@/domain/snapshot"

import { CaseCard, type CardLine } from "./case-card"

function Column(props: { readonly name: string; readonly count: number; readonly children: ReactNode }) {
  return (
    <section className="w-64 shrink-0 rounded-card bg-tray p-2">
      <h2 className="mb-2 flex items-baseline gap-2 px-1.5 pt-1 text-sm font-medium tracking-normal">
        {props.name}
        <span className="text-xs font-normal text-muted-foreground">{props.count}</span>
      </h2>
      <div className="flex flex-col gap-2">{props.children}</div>
    </section>
  )
}

function Watching({ watching }: { readonly watching: ReadonlyArray<Watch> }) {
  const [open, setOpen] = useState(false)
  if (watching.length === 0) return null
  return (
    <div className="px-1.5 pt-1 text-xs">
      <button className="text-muted-foreground hover:text-foreground" aria-expanded={open} onClick={() => setOpen(!open)}>
        Watching {watching.length} things
      </button>
      {open && (
        <div className="mt-2 -mx-1.5 flex flex-col gap-3 rounded-card border border-dashed border-foreground/25 p-3">
          {watching.map((w) => (
            <div key={w.title}>
              <div className="text-sm">{w.title}</div>
              <div className="mt-0.5 text-muted-foreground">{w.rule}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function CompletedCard(props: { readonly item: Handled; readonly onOpen: (() => void) | null }) {
  const content = (
    <>
      <div className="text-sm leading-snug font-medium text-foreground">{props.item.text}</div>
      {/* The check and time sit where an open card shows its deadline, so done cards read like the rest of the board. */}
      <div className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
        {/* Grey, not the lime accent: done work is the one column nobody needs to act on. */}
        <span className="flex shrink-0 items-center gap-1 tabular-nums">
          <span aria-hidden="true">✓</span>
          {props.item.at}
        </span>
        <span className="text-muted-foreground/60">·</span>
        <span className="truncate">{props.item.flat}</span>
      </div>
      {props.onOpen && <div className="mt-1 text-xs text-muted-foreground">View conversation</div>}
    </>
  )
  const classes = "relative w-full rounded-card bg-card p-3.5 text-left ring-1 ring-border transition-[box-shadow,transform] duration-200"
  return props.onOpen ? (
    <button className={`${classes} hover:-translate-y-0.5 hover:ring-foreground/25`} onClick={props.onOpen}>
      {content}
    </button>
  ) : (
    <div className={classes}>{content}</div>
  )
}

function line(c: Case, lane: Lane, seat: Seat, teams: Record<TeamKey, string>, decision: Decision | null): CardLine {
  if (decision && c.next._tag === "Decision" && c.next.aftermath) return { text: c.next.aftermath.status, isNext: false }
  if (lane === "waiting") return { text: waitingOn(c, seat, teams) ?? LANE_NAMES.waiting, isNext: false }
  return { text: c.next._tag === "Decision" ? c.next.main.label : c.next.label, isNext: true }
}

/**
 * The board: every open case in the column that says whose move it is, seen from the signed-in desk.
 *
 * @param props.cases - All open cases.
 * @param props.seat - Who is signed in.
 * @param props.teams - The teams' full names.
 * @param props.now - The current time on the snapshot day.
 * @param props.day - The date and time to show beside the heading.
 * @param props.decisions - Decisions already taken, by case id.
 * @param props.handled - What the AI finished today without a person.
 * @param props.watching - What the AI is keeping an eye on.
 * @param props.landed - The cases the latest event reached, so their cards can glow once.
 * @param props.onOpen - Called with a case id when a card is clicked.
 */
export function Board(props: {
  readonly cases: ReadonlyArray<Case>
  readonly seat: Seat
  readonly teams: Record<TeamKey, string>
  readonly now: ClockMinutes
  readonly day: string
  readonly decisions: Readonly<Record<string, Decision>>
  readonly handled: ReadonlyArray<Handled>
  readonly watching: ReadonlyArray<Watch>
  readonly landed: { readonly caseIds: ReadonlyArray<CaseId>; readonly step: number } | null
  readonly onOpen: (id: CaseId) => void
}) {
  const decisionOf = (c: Case) => props.decisions[c.id] ?? null
  return (
    <div className="flex min-h-full flex-col">
      <header className="mb-5 flex items-baseline gap-3">
        <h1 className="text-2xl">Cases</h1>
        <span className="font-mono text-xs text-muted-foreground uppercase">{props.day}</span>
      </header>
      <div className="flex items-start gap-4 overflow-x-auto pb-2">
        {LANES.map((lane) => {
          const inLane = byUrgency(props.cases.filter((c) => laneFor(c, props.seat, decisionOf(c)) === lane))
          return (
            <Column key={lane} name={LANE_NAMES[lane]} count={inLane.length}>
              {inLane.map((c) => {
                const landedAt = props.landed?.caseIds.includes(c.id) ? props.landed.step : null
                return (
                  <CaseCard
                    // A new key on each event restarts the glow when the same case gets news twice in a row.
                    key={landedAt === null ? c.id : `${c.id}@${landedAt}`}
                    c={c}
                    now={props.now}
                    line={line(c, lane, props.seat, props.teams, decisionOf(c))}
                    landedAt={landedAt}
                    onOpen={() => props.onOpen(c.id)}
                  />
                )
              })}
              {lane === "ai" && <Watching watching={props.watching} />}
            </Column>
          )
        })}
        <Column name={LANE_NAMES.done} count={props.handled.length}>
          {props.handled.map((h) => {
            // A bundled row has no completed case of its own; it opens the open case whose conversation holds the AI's answer.
            const target = h.case?.id ?? (props.cases.some((c) => c.id === h.id) ? h.id : null)
            return <CompletedCard key={h.id ?? h.at + h.text} item={h} onOpen={target ? () => props.onOpen(target) : null} />
          })}
        </Column>
      </div>
    </div>
  )
}
