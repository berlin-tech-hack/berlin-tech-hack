import { cn } from "cn"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { Guest, Message } from "@/domain/case"

const SHOWN = 3

function meta(m: Message, said: ReadonlyMap<Message, Guest>): string {
  const guest = said.get(m)
  return [m.who, m.at, guest && guest.language !== "English" && `in ${guest.language}`, guest?.waited && `waiting ${guest.waited}`]
    .filter(Boolean)
    .join(" · ")
}

/**
 * The conversation on a case: the guest's words on the left, our replies on the right.
 * Newest first under the reply box; oldest first when there is nothing left to reply, so it reads like a chat.
 *
 * @param props.messages - Every message on the case, oldest first.
 * @param props.lastWords - Each guest's latest message, which also says how long they have waited.
 * @param props.justNow - What the person just did, shown as the newest row.
 * @param props.oldestFirst - Read top to bottom in time order, with earlier messages folded above.
 */
export function Activity(props: {
  readonly messages: ReadonlyArray<Message>
  readonly lastWords: ReadonlyArray<{ readonly guest: Guest; readonly message: Message }>
  readonly justNow: string | null
  readonly oldestFirst: boolean
}) {
  const [all, setAll] = useState(false)
  const said = new Map(props.lastWords.map(({ guest, message }) => [message, guest]))
  const rows: ReadonlyArray<Message> = [
    ...(props.justNow ? [{ at: "Just now", who: "You", kind: "staff" as const, text: props.justNow }] : []),
    ...props.messages.toReversed(),
  ]
  if (rows.length === 0) return null
  const hidden = rows.length - SHOWN
  const latest = all ? rows : rows.slice(0, SHOWN)
  const more = hidden > 0 && (
    <Button variant="link" className="self-start text-xs" onClick={() => setAll(!all)}>
      {all ? "Show fewer" : `Show earlier (${hidden})`}
    </Button>
  )
  return (
    <section aria-label="Conversation" className="flex flex-col gap-4">
      {props.oldestFirst && more}
      {(props.oldestFirst ? latest.toReversed() : latest).map((m, index) => {
        if (m.kind === "event") {
          return (
            <p key={`${m.at}:${index}`} className="text-center text-xs text-muted-foreground">
              {m.at} · {m.text}
            </p>
          )
        }
        const guest = m.kind === "guest"
        return (
          <div key={`${m.at}:${m.who}:${index}`} className={cn("max-w-[88%]", !guest && "self-end text-right")}>
            <div className="mb-1 text-xs text-muted-foreground">{meta(m, said)}</div>
            <p
              className={cn(
                "rounded-2xl px-3.5 py-2.5 text-left text-sm leading-relaxed",
                guest ? "rounded-tl-md bg-tray" : "rounded-tr-md bg-card ring-1 ring-border ring-inset",
                m.kind === "auto" && "text-muted-foreground",
              )}
            >
              {m.text}
            </p>
          </div>
        )
      })}
      {!props.oldestFirst && more}
    </section>
  )
}
