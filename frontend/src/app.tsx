import { useMemo, useReducer } from "react"

import { advanceCase, loadCases } from "./api/cases"
import { loadHandled, mergeHandled } from "./api/handled"
import { usePolled } from "./api/use-polled"
import { initial, reduce } from "./app-state"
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
 * @param props.snapshot - The cases at the snapshot moment and what the day still brings.
 */
export function App({ snapshot }: { readonly snapshot: Snapshot }) {
  const [state, dispatch] = useReducer(reduce, initial)
  const [liveHandled, refreshHandled] = usePolled(loadHandled, NOTHING_HANDLED)
  const [liveCases, refreshCases] = usePolled(loadCases, NO_CASES)
  const handled = useMemo(() => mergeHandled(snapshot.handled, liveHandled), [snapshot.handled, liveHandled])
  const now = clockAfter(snapshot.now, snapshot.events, state.applied)
  // Live cases from the voice agent sit in front of the scripted snapshot cases, on the same board.
  const cases = useMemo(
    () => [...liveCases, ...snapshot.cases.map((c) => withEvents(c, snapshot.events, state.applied))],
    [snapshot, state.applied, liveCases],
  )
  // The card of the case the latest event belongs to glows once as the event lands.
  const landed = state.applied > 0 ? (snapshot.events[state.applied - 1]?.caseId ?? null) : null
  const opened = state.view._tag === "Case" ? state.view : null
  const openCase = opened ? cases.find((c) => c.id === opened.id) : undefined

  return (
    <div className="flex h-dvh">
      <Sidebar
        seat={state.seat}
        teams={snapshot.teams}
        view={state.view._tag === "GuestThread" ? "guest" : "cases"}
        onSeat={(seatId) => dispatch({ _tag: "SeatTaken", seatId })}
        onCases={() => dispatch({ _tag: "BoardOpened" })}
        onGuestThread={() => dispatch({ _tag: "GuestThreadOpened" })}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <main className="min-h-0 flex-1 overflow-auto p-6">
          {state.view._tag === "GuestThread" ? (
            <GuestThread />
          ) : opened && openCase ? (
            <CaseScreen
              // The key resets the call sheet, the reply box and the open details when another case is opened.
              key={openCase.id}
              c={openCase}
              related={cases.filter((c) => openCase.relatedIds.includes(c.id))}
              teams={snapshot.teams}
              now={now}
              decision={state.decisions[openCase.id] ?? null}
              onBoard={() => dispatch({ _tag: "BoardOpened" })}
              onDecide={(decision) => {
                // A live case's step is saved on the backend; a scripted snapshot case only changes this screen.
                if (!liveCases.some((c) => c.id === openCase.id)) return dispatch({ _tag: "Decided", id: openCase.id, decision })
                void advanceCase(openCase.id, state.seat.person).finally(() => {
                  refreshCases()
                  refreshHandled()
                })
              }}
              onUndo={() => dispatch({ _tag: "DecisionUndone", id: openCase.id })}
            />
          ) : (
            <Board
              cases={cases}
              seat={state.seat}
              teams={snapshot.teams}
              now={now}
              day={`${snapshot.day} · ${Clock.format(now)}`}
              decisions={state.decisions}
              handled={handled}
              watching={snapshot.watching}
              landed={landed ? { caseId: landed, step: state.applied } : null}
              onOpen={(id) => dispatch({ _tag: "CaseOpened", id })}
            />
          )}
        </main>
        {state.view._tag !== "GuestThread" && (
          <ReplayBar
            day={snapshot.day}
            start={snapshot.now}
            events={snapshot.events}
            applied={state.applied}
            onNext={() => dispatch({ _tag: "DayAdvanced", total: snapshot.events.length })}
            onBack={() => dispatch({ _tag: "DayRewound" })}
          />
        )}
      </div>
    </div>
  )
}
