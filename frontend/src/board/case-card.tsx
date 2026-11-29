import { cn } from "cn"

import type { Case } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import * as Due from "@/domain/due"

import { DueMark } from "./due-mark"

/** The card's last line: a next step gets its own footer, a status stays with the grey facts. */
export type CardLine = { readonly text: string; readonly isNext: boolean }

// The card's own flat is already on the deadline line, so only the other flats are named.
function otherFlats(c: Case): ReadonlyArray<string> {
  return (c.shared?.flats ?? []).map((entry) => entry.split(" · ")[0] ?? entry).filter((flat) => !c.flat.endsWith(flat))
}

/**
 * One case on the board: the title, when it is due and where, and the one line that says what happens next.
 *
 * @param props.c - The case.
 * @param props.now - The current time on the snapshot day.
 * @param props.line - The last line: the next step, or who the case is waiting on.
 * @param props.landedAt - Set while the latest event belongs to this case, which makes the card glow once.
 * @param props.onOpen - Called when the card is clicked.
 */
export function CaseCard(props: {
  readonly c: Case
  readonly now: ClockMinutes
  readonly line: CardLine
  readonly landedAt: number | null
  readonly onOpen: () => void
}) {
  const { c, now } = props
  const liveCall = Due.isLiveCall(c.due)
  const others = otherFlats(c)
  return (
    <button
      onClick={props.onOpen}
      className={cn(
        "relative w-full rounded-card bg-card p-3.5 text-left ring-1 ring-border transition-[box-shadow,transform] duration-200 hover:-translate-y-0.5 hover:ring-foreground/25",
        liveCall && "live-call-card animate-live-card-in pe-14",
        props.landedAt !== null && "animate-landed",
      )}
    >
      <div className={cn("text-sm leading-snug font-medium", c.foundBy === "data" && "pe-7")}>{c.title}</div>
      <div className="mt-1 flex items-center gap-1.5 text-xs">
        <DueMark due={c.due} now={now} />
        <span className="text-muted-foreground/60">·</span>
        <span className="truncate text-muted-foreground">{c.flat}</span>
      </div>
      {others.length > 0 && <div className="mt-1 truncate text-xs text-muted-foreground">Also {others.join(", ")}</div>}
      {props.line.isNext ? (
        <div className="mt-3 line-clamp-2 border-t pt-2.5 text-xs text-foreground">{props.line.text}</div>
      ) : (
        <div className="mt-1 line-clamp-2 text-xs text-muted-foreground">{props.line.text}</div>
      )}
      {c.foundBy === "data" && (
        <span title="Found by AI" aria-label="Found by AI" className="absolute end-3.5 top-3.5 rounded-full bg-muted px-1.5 py-0.5 text-[0.625rem] leading-none text-muted-foreground">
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
