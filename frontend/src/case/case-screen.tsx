import { XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import type { Case, TeamKey } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import type { Decision } from "@/domain/decision"

import { CaseView } from "./case-view"
import type { SendReply } from "./reply-dock"

/**
 * The place where a case is worked on: one case with the whole width, and the board one click back.
 *
 * @param props.c - The opened case.
 * @param props.related - The other open cases in the same flat.
 * @param props.teams - The teams' full names.
 * @param props.now - The current time on the snapshot day.
 * @param props.completed - When the case was completed and what was done, or null while it is open.
 * @param props.decision - The decision already taken on this case, or null.
 * @param props.onBoard - Called to go back to the board.
 * @param props.onDecide - Called with the decision when the person takes one.
 * @param props.onUndo - Called when the person takes the decision back.
 * @param props.onTick - Saves a task as done or open again, or null when ticks are not saved.
 * @param props.onReply - Sends a reply through the backend, or null when replies stay on screen.
 */
export function CaseScreen(props: {
  readonly c: Case
  readonly related: ReadonlyArray<Case>
  readonly teams: Record<TeamKey, string>
  readonly now: ClockMinutes
  readonly completed: { readonly at: string; readonly text: string } | null
  readonly decision: Decision | null
  readonly onBoard: () => void
  readonly onDecide: (decision: Decision) => void
  readonly onUndo: () => void
  readonly onTick: ((taskId: string, done: boolean) => void) | null
  readonly onReply: SendReply | null
}) {
  return (
    // The card itself does not scroll, so the close button stays in its corner while the columns scroll inside.
    <article className="animate-case-open @container relative h-full overflow-hidden rounded-card bg-card ring-1 ring-border">
      <Button size="icon-sm" variant="ghost" className="close-button absolute end-3 top-3 z-10 bg-card" aria-label="Back to the board" onClick={props.onBoard}>
        <XIcon />
      </Button>
      <div className="h-full overflow-auto @3xl:overflow-hidden">
        <CaseView c={props.c} related={props.related} teams={props.teams} now={props.now} completed={props.completed} decision={props.decision} onDecide={props.onDecide} onUndo={props.onUndo} onTick={props.onTick} onReply={props.onReply} />
      </div>
    </article>
  )
}
