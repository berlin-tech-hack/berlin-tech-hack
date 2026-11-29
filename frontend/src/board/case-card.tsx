import { cn } from "cn"

import type { Case } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import * as Due from "@/domain/due"

import { DueMark } from "./due-mark"

/**
 * One case on the board: the title, when it is due and where, and the one line that says what happens next.
 *
 * @param props.c - The case.
 * @param props.now - The current time on the snapshot day.
 * @param props.line - The quiet third line: the next step, or who the case is waiting on.
 * @param props.landedAt - Set while the latest event belongs to this case, which makes the card glow once.
 * @param props.onOpen - Called when the card is clicked.
 */
export function CaseCard(props: {
  readonly c: Case
  readonly now: ClockMinutes
  readonly line: string
  readonly landedAt: number | null
  readonly onOpen: () => void
}) {
  const { c, now } = props
  const isPill = Due.tier(c.due, now) === "now"
  const liveCall = Due.isLiveCall(c.due)
  return (
    <button
      onClick={props.onOpen}
      className={cn(
        "relative w-full rounded-card bg-card p-3.5 text-left ring-1 ring-border transition-[box-shadow,transform] duration-200 hover:-translate-y-0.5 hover:ring-foreground/25",
        liveCall && "live-call-card animate-live-card-in pe-14",
        props.landedAt !== null && "animate-landed",
      )}
    >
      <div className={cn("text-sm leading-snug font-medium", c.foundBy === "data" && "pe-6")}>{c.title}</div>
      <div className="mt-1.5 flex items-center gap-1.5 text-xs">
        <DueMark due={c.due} now={now} />
        {!isPill && <span className="text-muted-foreground/60">·</span>}
        <span className="truncate text-muted-foreground">{c.flat}</span>
      </div>
      <div className="mt-2 line-clamp-2 text-xs text-muted-foreground">{props.line}</div>
      {c.shared && (
        <div className="mt-2 text-xs text-muted-foreground">
          {c.shared.flats.map((flat) => (
            <div key={flat}>{flat}</div>
          ))}
        </div>
      )}
      {c.foundBy === "data" && (
        <span title="Found by AI" aria-label="Found by AI" className="absolute end-3.5 top-4 font-mono text-[0.5625rem] leading-none tracking-wider text-muted-foreground">
          AI
        </span>
      )}
      {liveCall && (
        <span className="absolute end-3.5 top-3.5 flex items-center gap-1.5 rounded-full bg-brand/55 px-2 py-1 text-[0.6875rem] font-medium leading-none">
          <span className="live-call-dot size-1.5 rounded-full bg-foreground" aria-hidden="true" />
          Live
        </span>
      )}
    </button>
  )
}
