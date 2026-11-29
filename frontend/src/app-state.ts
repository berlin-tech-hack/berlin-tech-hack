import type { CaseId } from "./domain/case"
import type { Decision } from "./domain/decision"
import { casesHandled } from "./domain/result"
import { SEATS, type Seat } from "./domain/seat"

/** What the main area shows. */
export type View =
  | { readonly _tag: "Board" }
  | { readonly _tag: "Case"; readonly id: CaseId }
  | { readonly _tag: "GuestThread" }

/** Everything the person has done in this session. Nothing here is saved anywhere yet. */
export type AppState = {
  readonly seat: Seat
  readonly view: View
  readonly decisions: Readonly<Record<string, Decision>>
  /** How many of the day's later events have happened. */
  readonly applied: number
  /** The guest's phone stays beside the board, so one recording shows a call and the case it opens. */
  readonly guestBeside: boolean
}

/** What a person can do in the app. */
export type Action =
  | { readonly _tag: "SeatTaken"; readonly seatId: string }
  | { readonly _tag: "BoardOpened" }
  | { readonly _tag: "GuestThreadOpened" }
  | { readonly _tag: "GuestBesideToggled" }
  | { readonly _tag: "CaseOpened"; readonly id: CaseId }
  | { readonly _tag: "PathChanged"; readonly path: string }
  | {
      readonly _tag: "Decided"
      readonly id: CaseId
      readonly decision: Decision
    }
  | { readonly _tag: "DecisionUndone"; readonly id: CaseId }
  | { readonly _tag: "DayAdvanced"; readonly total: number }
  | { readonly _tag: "DayRewound" }

/**
 * The view a URL path names; anything unknown is the board.
 *
 * @param path - A location pathname, like `/cases/c-12`.
 * @returns The view it shows.
 */
export function viewOf(path: string): View {
  if (path === "/guest") return { _tag: "GuestThread" }
  const match = /^\/cases\/([^/]+)$/.exec(path)
  if (match?.[1])
    return { _tag: "Case", id: decodeURIComponent(match[1]) as CaseId }
  return { _tag: "Board" }
}

/**
 * The URL path that shows a view.
 *
 * @param view - What the main area shows.
 * @returns Its pathname.
 */
export function pathOf(view: View): string {
  switch (view._tag) {
    case "Board":
      return "/"
    case "Case":
      return `/cases/${encodeURIComponent(view.id)}`
    case "GuestThread":
      return "/guest"
  }
}

/** The app as it opens: Lena's board at the snapshot moment, or the view its URL names. */
export const initial: AppState = {
  seat: SEATS[0],
  view: viewOf(window.location.pathname),
  decisions: {},
  applied: 0,
  guestBeside: false,
}

/**
 * Apply one action to the app's state.
 *
 * @param state - The state before the action.
 * @param action - What the person did.
 * @returns The state after it.
 */
export function reduce(state: AppState, action: Action): AppState {
  switch (action._tag) {
    case "SeatTaken":
      return {
        ...state,
        seat: SEATS.find((s) => s.id === action.seatId) ?? state.seat,
      }
    case "BoardOpened":
      return { ...state, view: { _tag: "Board" } }
    case "GuestThreadOpened":
      return { ...state, view: { _tag: "GuestThread" }, guestBeside: false }
    case "GuestBesideToggled":
      // Turning it on from the guest page lands on the board, which is what sits beside the phone.
      return {
        ...state,
        guestBeside: !state.guestBeside,
        view:
          state.view._tag === "GuestThread" ? { _tag: "Board" } : state.view,
      }
    case "CaseOpened":
      return { ...state, view: { _tag: "Case", id: action.id } }
    case "PathChanged": {
      const view = viewOf(action.path)
      return {
        ...state,
        view,
        guestBeside: view._tag === "GuestThread" ? false : state.guestBeside,
      }
    }
    case "Decided":
      return {
        ...state,
        decisions: { ...state.decisions, [action.id]: action.decision },
      }
    case "DecisionUndone":
      return {
        ...state,
        decisions: Object.fromEntries(
          Object.entries(state.decisions).filter(([id]) => id !== action.id)
        ),
      }
    case "DayAdvanced":
      return { ...state, applied: Math.min(state.applied + 1, action.total) }
    case "DayRewound":
      return { ...state, applied: Math.max(state.applied - 1, 0) }
    default:
      return casesHandled(action)
  }
}
