import { cn } from "cn"

import type { ClockMinutes } from "@/domain/clock"
import * as Due from "@/domain/due"

/**
 * A deadline in one place and wording everywhere: grey when far, black within two hours, a dark pill when due now.
 *
 * @param props.due - The deadline.
 * @param props.now - The current time on the snapshot day.
 * @param props.prefix - Text before a deadline that is not due yet, such as "Due " inside a case.
 */
export function DueMark(props: { readonly due: Due.Due; readonly now: ClockMinutes; readonly prefix?: string }) {
  const tier = Due.tier(props.due, props.now)
  if (tier === "now") {
    return <span className="shrink-0 rounded-full bg-destructive px-2 py-0.5 text-[0.6875rem] font-medium leading-4 text-white">Due now</span>
  }
  return (
    <span className={cn("shrink-0 tabular-nums", tier === "later" && "text-muted-foreground")}>
      {props.prefix}
      {Due.label(props.due, props.now)}
    </span>
  )
}
