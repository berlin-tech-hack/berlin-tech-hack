import { useEffect, useMemo, useReducer, useState } from "react"

import { loadHandled, mergeHandled } from "./api/handled"
import { initial, reduce } from "./app-state"
import { Board } from "./board/board"
import { CaseScreen } from "./case/case-screen"
import * as Clock from "./domain/clock"
import { clockAfter, withEvents } from "./domain/day"
import type { Snapshot } from "./domain/snapshot"
import { Sidebar } from "./frame/sidebar"
import { GuestThread } from "./guest/guest-thread"
import { ReplayBar } from "./replay/replay-bar"

/**
 * The whole app: Arbio's sidebar, the board or an opened case, and the bar that replays the day.
 *
 * @param props.snapshot - The cases at the snapshot moment and what the day still brings.
 */
export function App({ snapshot }: { readonly snapshot: Snapshot }) {
  const [state, dispatch] = useReducer(reduce, initial)
  const [handled, setHandled] = useState(snapshot.handled)
  useEffect(() => {
    const controller = new AbortController()
    let loading = false
    const refresh = async () => {
      if (loading) return
      loading = true
      try {
        setHandled(mergeHandled(snapshot.handled, await loadHandled(controller.signal)))
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          // The bundled snapshot remains visible when the local API is offline.
        }
      } finally {
        loading = false
      }
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), 5_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [snapshot.handled])
  const now = clockAfter(snapshot.now, snapshot.events, state.applied)
  const cases = useMemo(
    () => snapshot.cases.map((c) => withEvents(c, snapshot.events, state.applied)),
    [snapshot, state.applied],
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
              onDecide={(decision) => dispatch({ _tag: "Decided", id: openCase.id, decision })}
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
