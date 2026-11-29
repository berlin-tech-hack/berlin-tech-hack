import { useCallback } from "react"

import { loadCopilot } from "@/api/copilot"
import { usePolled } from "@/api/use-polled"
import { DueMark } from "@/board/due-mark"
import { guestNames, lastWords, type Case, type TeamKey } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import { effects, tasksAfter, type Decision } from "@/domain/decision"
import * as Due from "@/domain/due"
import { LANE_NAMES } from "@/domain/lane"

import { Activity } from "./activity"
import { DecisionBlock } from "./decision-block"
import { Details } from "./details"
import { ReplyDock, type SendReply } from "./reply-dock"
import { Todos } from "./todos"

function whoseMove(c: Case, teams: Record<TeamKey, string>, decision: Decision | null): string {
  if (decision) return c.next._tag === "Decision" && c.next.aftermath ? c.next.aftermath.status : LANE_NAMES.ai
  return c.holder === "ai" ? LANE_NAMES.ai : `Needs ${teams[c.team]}`
}

// Only shown when the cause reaches other flats too. A wrong automatic answer is already in the summary, so it is not repeated here.
function flags(c: Case): ReadonlyArray<readonly [string, string]> {
  return c.shared ? [["Whole building", `${c.shared.cause}. Also: ${c.shared.flats.join("; ")}.`]] : []
}

/**
 * An opened case: the case and its decision on the left, the conversation on the right with the reply on top.
 *
 * @param props.c - The case, including any events that have happened since the snapshot.
 * @param props.related - The other open cases in the same flat.
 * @param props.teams - The teams' full names.
 * @param props.now - The current time on the snapshot day.
 * @param props.completed - When the case was completed and what was done, or null while it is open.
 * @param props.decision - The decision already taken on this case, or null.
 * @param props.onDecide - Called with the decision when the person takes one.
 * @param props.onUndo - Called when the person takes the decision back.
 * @param props.onTick - Saves a task as done or open again, or null when ticks are not saved.
 * @param props.onReply - Sends a reply through the backend, or null when replies stay on screen.
 */
export function CaseView(props: {
  readonly c: Case
  readonly related: ReadonlyArray<Case>
  readonly teams: Record<TeamKey, string>
  readonly now: ClockMinutes
  readonly completed: { readonly at: string; readonly text: string } | null
  readonly decision: Decision | null
  readonly onDecide: (decision: Decision) => void
  readonly onUndo: () => void
  readonly onTick: ((taskId: string, done: boolean) => void) | null
  readonly onReply: SendReply | null
}) {
  const { c, decision } = props
  const caseId = c.id
  // Live cases have no prepared draft; the backend's suggested reply fills that gap and follows the call as it goes.
  const load = useCallback((signal: AbortSignal) => loadCopilot(caseId, signal), [caseId])
  const [copilot] = usePolled(load, null)
  const outcome = decision && c.next._tag === "Decision" && c.next.aftermath ? effects(c.next.aftermath, decision) : null
  const draft = outcome?.reply ?? c.draft ?? (copilot?.suggested_reply || null)
  const { completed } = props
  // A finished case is named by what was done, the same sentence as its card under "Done today".
  const title = completed?.text ?? c.title
  const status = completed ? [] : [c.urgency, whoseMove(c, props.teams, decision), c.foundBy === "data" ? "Found by AI" : null].filter(Boolean)
  const liveCall = Due.isLiveCall(c.due)
  const shown = flags(c)

  return (
    <div className="grid @3xl:h-full @3xl:grid-cols-[minmax(0,1fr)_25rem]">
      <div className="space-y-10 px-10 pt-8 pb-12 @3xl:overflow-auto">
        <header className="pe-12 @3xl:pe-0">
          {liveCall && (
            <div className="mb-3 flex w-fit items-center gap-2 rounded-full bg-brand/55 px-3 py-1.5 text-xs font-medium" aria-live="polite">
              <span className="live-call-dot size-2 rounded-full bg-foreground" aria-hidden="true" />
              Live call · details update automatically
            </div>
          )}
          <div className="text-xs text-muted-foreground">
            {c.flat} · {guestNames(c)}
          </div>
          <h2 className="mt-1.5 text-2xl leading-tight">{title}</h2>
          <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            {completed ? (
              <span className="text-muted-foreground tabular-nums">✓ Completed {completed.at}</span>
            ) : (
              <DueMark due={c.due} now={props.now} prefix="Due " />
            )}
            {status.map((part) => (
              <span key={part} className="flex items-center gap-2">
                <span className="text-muted-foreground/50">·</span>
                {part}
              </span>
            ))}
          </div>
          {c.summary !== title && <p className="mt-4 max-w-prose leading-relaxed text-foreground/80">{c.summary}</p>}
          {shown.length > 0 && (
            <div className="mt-4 max-w-prose space-y-1 text-sm">
              {shown.map(([label, text]) => (
                <p key={label + text}>
                  <span className="font-medium">{label}.</span> {text}
                </p>
              ))}
            </div>
          )}
        </header>

        {completed ? (
          c.attempts.length > 0 && (
            // What was done sits where an open case asks for its decision.
            <ul className="space-y-1.5 border-t pt-8 text-sm">
              {c.attempts.map((a) => (
                <li key={a.text + a.note} className="flex items-start gap-3 text-muted-foreground">
                  <span className="mt-0.5 grid size-4 shrink-0 place-items-center rounded-sm bg-foreground text-[0.5625rem] text-background" aria-hidden="true">
                    ✓
                  </span>
                  <span>
                    <span className="text-foreground">{a.text}</span> · {a.note}
                  </span>
                </li>
              ))}
            </ul>
          )
        ) : (
          <div className="border-t pt-8">
            <DecisionBlock next={c.next} decision={decision} onDecide={props.onDecide} onUndo={props.onUndo} />
          </div>
        )}
        <Todos tasks={tasksAfter(c, decision)} teams={props.teams} onTick={props.onTick} />
        <Details c={c} related={props.related} />
      </div>

      {/* The top padding leaves room for the close button, which sits over this column's corner. */}
      <aside className="space-y-6 border-t bg-canvas/50 px-7 pt-14 pb-8 @3xl:overflow-auto @3xl:border-t-0 @3xl:border-s">
        {!completed && <ReplyDock guests={c.guests} draft={draft} onSend={props.onReply} />}
        <Activity messages={c.messages} lastWords={lastWords(c)} justNow={outcome?.activity ?? null} oldestFirst={completed !== null} />
      </aside>
    </div>
  )
}
