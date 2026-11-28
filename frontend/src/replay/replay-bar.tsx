import { Button } from "@/components/ui/button"
import * as Clock from "@/domain/clock"
import type { ClockMinutes } from "@/domain/clock"
import { clockAfter, type DayEvent } from "@/domain/day"

/**
 * The thin bar the presenter uses to step through what the data pack says happens later in the day.
 *
 * @param props.day - The snapshot date, for example "Sat 28 Nov".
 * @param props.start - The snapshot time.
 * @param props.events - The day's events, in order.
 * @param props.applied - How many of them have happened.
 * @param props.onNext - Called to let the next event happen.
 * @param props.onBack - Called to take the latest event back.
 */
export function ReplayBar(props: {
  readonly day: string
  readonly start: ClockMinutes
  readonly events: ReadonlyArray<DayEvent>
  readonly applied: number
  readonly onNext: () => void
  readonly onBack: () => void
}) {
  const last = props.events[props.applied - 1]
  const next = props.events[props.applied]
  return (
    <div className="mx-6 mb-4 flex shrink-0 items-center gap-3 rounded-xl bg-primary px-4 py-2 text-xs text-primary-foreground">
      <span className="font-mono">{Clock.format(clockAfter(props.start, props.events, props.applied))}</span>
      <span className="min-w-0 flex-1 truncate opacity-70">{last ? last.text : `${props.day} · nothing has happened yet`}</span>
      <span className="opacity-50">{next ? `next ${next.at}` : "end of day"}</span>
      <Button size="xs" variant="ghost" className="text-primary-foreground hover:bg-white/10 hover:text-primary-foreground" disabled={props.applied === 0} onClick={props.onBack}>
        Back
      </Button>
      <Button size="xs" className="bg-primary-foreground text-primary hover:bg-primary-foreground/85" disabled={!next} onClick={props.onNext}>
        Next event
      </Button>
    </div>
  )
}
