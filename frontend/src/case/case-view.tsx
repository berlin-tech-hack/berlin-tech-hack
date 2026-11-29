import { useState } from "react"

import { DueMark } from "@/board/due-mark"
import { guestNames, lastWords, type Case, type TeamKey } from "@/domain/case"
import type { ClockMinutes } from "@/domain/clock"
import { effects, tasksAfter, type Decision } from "@/domain/decision"
import * as Due from "@/domain/due"
import { LANE_NAMES } from "@/domain/lane"

import { Activity } from "./activity"
import { Changes } from "./changes"
import { CopilotPanel } from "./copilot"
import { DecisionBlock } from "./decision-block"
import { Details } from "./details"
import { ReplyDock, type Picked, type SendReply } from "./reply-dock"
import { Todos } from "./todos"

function whoseMove(c: Case, teams: Record<TeamKey, string>, decision: Decision | null): string {
  if (decision) return c.next._tag === "Decision" && c.next.aftermath ? c.next.aftermath.status : LANE_NAMES.ai
  return c.holder === "ai" ? LANE_NAMES.ai : `Needs ${teams[c.team]}`
}

// Only shown when it applies: a wrong automatic answer went out, or the cause reaches other flats too.
function flags(c: Case): ReadonlyArray<readonly [string, string]> {
  const wrong = c.attempts
    .filter((a) => a.note.startsWith("Wrong"))
    .map((a): readonly [string, string] => {
      const what = a.note.replace(/^Wrong:\s*/, "")
      return ["Wrong answer sent", `${a.text}. ${what.charAt(0).toUpperCase()}${what.slice(1)}.`]
    })
  const building = c.shared ? ([["Whole building", `${c.shared.cause}. Also: ${c.shared.flats.join("; ")}.`]] as const) : []
  return [...wrong, ...building]
}

/**
 * An opened case: the guest's words and the decision in a wide column with the conversation under them,
 * the to-dos and booking in a narrow rail, and the reply pinned to the bottom.
 *
 * @param props.c - The case, including any events that have happened since the snapshot.
 * @param props.related - The other open cases in the same flat.
 * @param props.teams - The teams' full names.
 * @param props.now - The current time on the snapshot day.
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
  readonly completedAt: string | null
  readonly decision: Decision | null
  readonly onDecide: (decision: Decision) => void
  readonly onUndo: () => void
  readonly onTick: ((taskId: string, done: boolean) => void) | null
  readonly onReply: SendReply | null
}) {
  const { c, decision } = props
  const [picked, setPicked] = useState<Picked | null>(null)
  const said = lastWords(c)
  const outcome = decision && c.next._tag === "Decision" && c.next.aftermath ? effects(c.next.aftermath, decision) : null
  // Messages already shown as the guest's words are left out of the activity, so nothing is read twice.
  const shown = new Set(said.map((s) => s.message))
  const history = c.messages.filter((m) => !shown.has(m)).toReversed()
  const completed = props.completedAt !== null
  const status = [c.urgency, completed ? null : whoseMove(c, props.teams, decision), c.foundBy === "data" ? "Found by AI" : null].filter(Boolean)
  const liveCall = Due.isLiveCall(c.due)

  return (
    <div className="flex flex-1 flex-col gap-8">
      <header className="pe-12">
        {liveCall && (
          <div className="mb-3 flex w-fit items-center gap-2 rounded-full bg-brand/55 px-3 py-1.5 text-xs font-medium" aria-live="polite">
            <span className="live-call-dot size-2 rounded-full bg-foreground" aria-hidden="true" />
            Live call · details update automatically
          </div>
        )}
        {completed && (
          <div className="mb-3 flex w-fit items-center gap-2 rounded-full bg-brand/55 px-3 py-1.5 text-xs font-medium">
            <span aria-hidden="true">✓</span>
            Completed · {props.completedAt}
          </div>
        )}
        <div className="text-xs text-muted-foreground">
          {c.flat} · {guestNames(c)}
        </div>
        <h2 className="mt-1.5 text-2xl leading-tight">{c.title}</h2>
        <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          {!completed && <DueMark due={c.due} now={props.now} prefix="Due " />}
          {status.map((part, index) => (
            <span key={part} className="flex items-center gap-2">
              {(!completed || index > 0) && <span className="text-muted-foreground/50">·</span>}
              {part}
            </span>
          ))}
        </div>
        <p className="mt-4 max-w-prose leading-relaxed text-foreground/80">{c.summary}</p>
      </header>

      {flags(c).length > 0 && (
        <div className="space-y-1 text-sm">
          {flags(c).map(([label, text]) => (
            <p key={label + text}>
              <span className="font-medium">{label}.</span> {text}
            </p>
          ))}
        </div>
      )}

      <div className="@container">
        <div className="grid items-start gap-10 @2xl:grid-cols-[minmax(0,1fr)_17rem]">
          <div className="space-y-8">
            <div className="space-y-5">
              {said.map(({ guest, message }) => (
                <div key={guest.name}>
                  <div className="mb-1.5 text-xs text-muted-foreground">
                    {[guest.first, message.at, guest.language !== "English" && `in ${guest.language}`, guest.waited && `no person has answered for ${guest.waited}`]
                      .filter(Boolean)
                      .join(" · ")}
                  </div>
                  <div className="inline-block max-w-prose rounded-2xl rounded-tl-md bg-muted px-4 py-3 text-sm leading-relaxed">{message.text}</div>
                </div>
              ))}
              {!completed && <DecisionBlock next={c.next} decision={decision} onDecide={props.onDecide} onUndo={props.onUndo} />}
            </div>
            <Changes changes={c.changes} />
            <Activity messages={history} justNow={outcome?.activity ?? null} />
          </div>
          <div className="space-y-8">
            {!completed && <CopilotPanel caseId={c.id} teams={props.teams} onUse={(text) => setPicked((p) => ({ text, n: (p?.n ?? 0) + 1 }))} />}
            <Todos tasks={tasksAfter(c, decision)} teams={props.teams} onTick={props.onTick} />
            <Details c={c} related={props.related} />
          </div>
        </div>
      </div>

      {!completed && <ReplyDock guests={c.guests} draft={outcome?.reply ?? c.draft} picked={picked} onSend={props.onReply} />}
    </div>
  )
}
