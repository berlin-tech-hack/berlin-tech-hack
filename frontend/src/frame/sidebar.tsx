import { cn } from "cn"

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
} from "@/components/ui/select"
import type { TeamKey } from "@/domain/case"
import { initials, SEATS, type Seat } from "@/domain/seat"

const item =
  "rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-tray"

function seatTeam(seat: Seat, teams: Record<TeamKey, string>): string {
  return seat.city ? `${teams[seat.team]} ${seat.city}` : teams[seat.team]
}

/**
 * Arbio's left sidebar: the product name, the pages, and who is signed in.
 *
 * @param props.seat - Who is signed in.
 * @param props.teams - The teams' full names.
 * @param props.view - Which page is showing.
 * @param props.onSeat - Called with a seat id when another desk is chosen. In the product this is the login.
 * @param props.onCases - Called when "Cases" is chosen.
 * @param props.onGuestThread - Called when the guest thread stand-in is chosen.
 * @param props.guestBeside - Whether the guest thread sits beside the board.
 * @param props.onGuestBeside - Called to put the guest thread beside the board, or take it away.
 */
export function Sidebar(props: {
  readonly seat: Seat
  readonly teams: Record<TeamKey, string>
  readonly view: "cases" | "guest"
  readonly onSeat: (seatId: string) => void
  readonly onCases: () => void
  readonly onGuestThread: () => void
  readonly guestBeside: boolean
  readonly onGuestBeside: () => void
}) {
  return (
    <aside className="flex w-56 shrink-0 flex-col gap-1 border-r p-4">
      <div className="mb-5 px-3 text-xl font-medium tracking-tight">arbio</div>
      <button
        className={cn(item, props.view === "cases" && "bg-tray")}
        onClick={props.onCases}
      >
        Cases
      </button>
      <div className="mt-6 mb-2 px-3 label-mono">Demo</div>
      <button
        className={cn(item, props.view === "guest" && "bg-tray")}
        onClick={props.onGuestThread}
      >
        Guest thread
      </button>
      <button
        className={cn(item, props.guestBeside && "bg-tray")}
        aria-pressed={props.guestBeside}
        onClick={props.onGuestBeside}
      >
        Guest beside the board
      </button>

      <div className="mt-auto">
        <div className="mb-2 px-3 label-mono">Signed in as</div>
        <Select
          value={props.seat.id}
          onValueChange={(seatId) => seatId && props.onSeat(seatId)}
        >
          <SelectTrigger
            aria-label="Signed in as"
            className="h-auto! w-full gap-2.5 rounded-xl border-transparent py-2 pl-2 hover:bg-tray"
          >
            <span className="grid size-8 shrink-0 place-items-center rounded-full bg-brand font-mono text-[0.6875rem]">
              {initials(props.seat)}
            </span>
            <span className="min-w-0 flex-1 text-left">
              <span className="block truncate text-sm">
                {props.seat.person}
              </span>
              <span className="block truncate text-xs text-muted-foreground">
                {seatTeam(props.seat, props.teams)}
              </span>
            </span>
          </SelectTrigger>
          {/* The sidebar is narrower than a name plus a team, so the list sizes to its content and opens upwards from the trigger. */}
          <SelectContent
            side="top"
            align="start"
            alignItemWithTrigger={false}
            className="w-auto! min-w-(--anchor-width) rounded-xl p-1"
          >
            {SEATS.map((seat) => (
              <SelectItem
                key={seat.id}
                value={seat.id}
                className="rounded-lg py-1.5 pl-2.5"
              >
                <span>
                  <span className="block">{seat.person}</span>
                  <span className="block text-xs text-muted-foreground">
                    {seatTeam(seat, props.teams)}
                  </span>
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    </aside>
  )
}
