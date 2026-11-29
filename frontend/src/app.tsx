import { useEffect, useMemo, useReducer } from "react"

import {
  decideCase,
  loadBoard,
  nextEvent,
  resetDay,
  tickTask,
} from "./api/board"
import { advanceCase, loadCases } from "./api/cases"
import { loadHandled, mergeHandled } from "./api/handled"
import { sendReply } from "./api/reply"
import { usePolled } from "./api/use-polled"
import { initial, pathOf, reduce } from "./app-state"
import { Board } from "./board/board"
import { CaseScreen } from "./case/case-screen"
import * as Clock from "./domain/clock"
import { clockAfter, withEvents } from "./domain/day"
import type { Case } from "./domain/case"
import type { Handled, Snapshot } from "./domain/snapshot"
import { Sidebar } from "./frame/sidebar"
import { GuestThread } from "./guest/guest-thread"
import { ReplayBar } from "./replay/replay-bar"

const NO_CASES: ReadonlyArray<Case> = []
const NOTHING_HANDLED: ReadonlyArray<Handled> = []

/**
 * The whole app: Arbio's sidebar, the board or an opened case, and the bar that replays the day.
 *
 * @param props.snapshot - The bundled cases and day, shown until the backend's board arrives and kept when it never does.
 */
export function App({ snapshot: bundled }: { readonly snapshot: Snapshot }) {
  const [state, dispatch] = useReducer(reduce, initial)
  const path = pathOf(state.view)
  useEffect(() => {
    if (window.location.pathname !== path)
      window.history.pushState(null, "", path)
  }, [path])
  useEffect(() => {
    const onPop = () =>
      dispatch({ _tag: "PathChanged", path: window.location.pathname })
    window.addEventListener("popstate", onPop)
    return () => window.removeEventListener("popstate", onPop)
  }, [])
  const caseOpen = state.view._tag === "Case"
  useEffect(() => {
    if (!caseOpen) return
    const onKey = (e: KeyboardEvent) => {
      // Escape inside an open select or a half-written reply belongs to that control, not to the case.
      if (e.key !== "Escape" || e.defaultPrevented) return
      const target = e.target as HTMLElement | null
      if (target?.closest("input, textarea, select, [contenteditable=true]"))
        return
      dispatch({ _tag: "BoardOpened" })
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [caseOpen])
  const [board, refreshBoard] = usePolled(loadBoard, {
    snapshot: bundled,
    decisions: {},
    saved: false,
    applied: 0,
  })
  const snapshot = board.snapshot
  // Without the backend a decision still works, but only in this tab.
  const decisions = board.saved ? board.decisions : state.decisions
  const [liveHandled, refreshHandled] = usePolled(loadHandled, NOTHING_HANDLED)
  const [liveCases, refreshCases] = usePolled(loadCases, NO_CASES)
  const handled = useMemo(
    () => mergeHandled(snapshot.handled, liveHandled),
    [snapshot.handled, liveHandled]
  )
  // With the backend the day is replayed there, and its events are already in the cases; without it, in this tab.
  const applied = board.saved ? board.applied : state.applied
  const now = clockAfter(snapshot.now, snapshot.events, applied)
  // Live cases from the voice agent sit in front of the scripted snapshot cases, on the same board.
  const cases = useMemo(
    () => [
      ...liveCases,
      ...snapshot.cases.map((c) =>
        board.saved ? c : withEvents(c, snapshot.events, applied)
      ),
    ],
    [snapshot, board.saved, applied, liveCases]
  )
  // The cards of the case the latest event belongs to, and of every case a rule changed because of it, glow once.
  const latest =
    applied > 0 ? (snapshot.events[applied - 1]?.caseId ?? null) : null
  const landed = latest
    ? [
        latest,
        ...snapshot.cases
          .filter((c) => c.changes.some((ch) => ch.step === applied))
          .map((c) => c.id),
      ]
    : []
  const opened = state.view._tag === "Case" ? state.view : null
  const completedItem = opened ? handled.find((item) => item.case?.id === opened.id) : undefined
  const openCase = opened ? cases.find((c) => c.id === opened.id) ?? completedItem?.case : undefined
  const openIsCompleted = Boolean(completedItem)
  const openIsLive = openCase && !openIsCompleted ? liveCases.some((c) => c.id === openCase.id) : false

  return (
    <div className="flex h-dvh">
      <Sidebar
        seat={state.seat}
        teams={snapshot.teams}
        view={state.view._tag === "GuestThread" ? "guest" : "cases"}
        guestBeside={state.guestBeside}
        onGuestBeside={() => dispatch({ _tag: "GuestBesideToggled" })}
        onSeat={(seatId) => dispatch({ _tag: "SeatTaken", seatId })}
        onCases={() => dispatch({ _tag: "BoardOpened" })}
        onGuestThread={() => dispatch({ _tag: "GuestThreadOpened" })}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <main
          className={
            state.guestBeside
              ? "flex min-h-0 flex-1 gap-6 overflow-auto p-6"
              : "min-h-0 flex-1 overflow-auto p-6"
          }
        >
          {/* One element for both layouts: a remount would hang up the guest's call. */}
          {(state.guestBeside || state.view._tag === "GuestThread") && (
            <div
              className={
                state.guestBeside
                  ? "sticky top-0 shrink-0 self-start"
                  : undefined
              }
            >
              <GuestThread />
            </div>
          )}
          <div className={state.guestBeside ? "min-w-0 flex-1" : "contents"}>
            {state.view._tag === "GuestThread" &&
            !state.guestBeside ? null : opened && openCase ? (
              <CaseScreen
                // The key resets the call sheet, the reply box and the open details when another case is opened.
                key={openCase.id}
                c={openCase}
                related={cases.filter((c) =>
                  openCase.relatedIds.includes(c.id)
                )}
                teams={snapshot.teams}
                now={now}
                completed={completedItem ? { at: completedItem.at, text: completedItem.text } : null}
                decision={decisions[openCase.id] ?? null}
                onBoard={() => dispatch({ _tag: "BoardOpened" })}
                onDecide={(decision) => {
                  if (openIsCompleted) return
                  // A live case's step moves its ticket on the backend; a board case saves the decision itself.
                  if (openIsLive) {
                    void advanceCase(openCase.id, state.seat.person).finally(
                      () => {
                        refreshCases()
                        refreshHandled()
                      }
                    )
                    return
                  }
                  if (!board.saved)
                    return dispatch({
                      _tag: "Decided",
                      id: openCase.id,
                      decision,
                    })
                  void decideCase(
                    openCase.id,
                    decision,
                    state.seat.person
                  ).finally(refreshBoard)
                }}
                onUndo={() => {
                  if (openIsCompleted) return
                  if (openIsLive || !board.saved)
                    return dispatch({ _tag: "DecisionUndone", id: openCase.id })
                  void decideCase(openCase.id, null, state.seat.person).finally(
                    refreshBoard
                  )
                }}
                onTick={
                  board.saved && !openIsLive && !openIsCompleted
                    ? (taskId, done) => {
                        // Written like the scripted ticks, "Lena, 09:04", on the replayed day's clock.
                        const by = done
                          ? `${state.seat.person.split(" ")[0]}, ${Clock.format(now)}`
                          : null
                        void tickTask(
                          openCase.id,
                          taskId,
                          done ? "done" : "open",
                          by
                        ).finally(refreshBoard)
                      }
                    : null
                }
                onReply={
                  !openIsCompleted && (openIsLive || board.saved)
                    ? async (text, sms) => {
                        const outcome = await sendReply(
                          openCase.id,
                          text,
                          state.seat.person,
                          sms
                        )
                        if (openIsLive) refreshCases()
                        else refreshBoard()
                        return outcome
                      }
                    : null
                }
              />
            ) : (
              <Board
                cases={cases}
                seat={state.seat}
                teams={snapshot.teams}
                now={now}
                day={`${snapshot.day} · ${Clock.format(now)}`}
                decisions={decisions}
                handled={handled}
                watching={snapshot.watching}
                landed={
                  landed.length > 0 ? { caseIds: landed, step: applied } : null
                }
                onOpen={(id) => dispatch({ _tag: "CaseOpened", id })}
              />
            )}
          </div>
        </main>
        {(state.view._tag !== "GuestThread" || state.guestBeside) && (
          <ReplayBar
            day={snapshot.day}
            start={snapshot.now}
            events={snapshot.events}
            applied={applied}
            resets={board.saved}
            onNext={() =>
              board.saved
                ? nextEvent().finally(refreshBoard)
                : dispatch({
                    _tag: "DayAdvanced",
                    total: snapshot.events.length,
                  })
            }
            onBack={() =>
              board.saved
                ? resetDay().finally(refreshBoard)
                : dispatch({ _tag: "DayRewound" })
            }
          />
        )}
      </div>
    </div>
  )
}
