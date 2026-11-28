import { Timeline, TimelineDescription, TimelineItem, TimelineTime, TimelineTitle } from "@ui-sdk/react/timeline"
import { cn } from "cn"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { Message } from "@/domain/case"

const SHOWN = 6

/**
 * What happened on a case so far, newest first: the guest, the automatic replies and colleagues in one list.
 *
 * @param props.messages - The messages to list, newest first.
 * @param props.justNow - What the person just did, shown as the newest row.
 */
export function Activity(props: { readonly messages: ReadonlyArray<Message>; readonly justNow: string | null }) {
  const [all, setAll] = useState(false)
  const rows: ReadonlyArray<Message> = [
    ...(props.justNow ? [{ at: "Just now", who: "You", kind: "staff" as const, text: props.justNow }] : []),
    ...props.messages,
  ]
  if (rows.length === 0) return null
  const hidden = rows.length - SHOWN
  return (
    <section>
      <h3 className="label-mono mb-3">Activity</h3>
      <Timeline aria-label="Activity">
        {(all ? rows : rows.slice(0, SHOWN)).map((m, index) => (
          <TimelineItem
            key={`${m.at}:${m.who}:${index}`}
            className={cn("grid grid-cols-[4.75rem_1fr] gap-x-4 rounded-md py-1.5 text-sm outline-offset-2", m.kind === "auto" && "text-muted-foreground")}
          >
            <TimelineTime className="pt-0.5 text-xs whitespace-nowrap text-muted-foreground">{m.at}</TimelineTime>
            <div className="line-clamp-2">
              {m.who && <TimelineTitle className="inline font-medium">{m.who} </TimelineTitle>}
              <TimelineDescription className="inline">{m.text}</TimelineDescription>
            </div>
          </TimelineItem>
        ))}
      </Timeline>
      {hidden > 0 && (
        <Button variant="link" className="mt-2 text-xs" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show earlier (${hidden})`}
        </Button>
      )}
    </section>
  )
}
