import { cn } from "cn"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import type { Guest } from "@/domain/case"

function clip(text: string, length: number): string {
  return text.length > length ? `${text.slice(0, length).trimEnd()}…` : text
}

function ReplyBox(props: { readonly guest: Guest; readonly draft: string | null }) {
  const [sent, setSent] = useState(false)
  const { guest } = props
  if (sent) {
    return (
      <p className="text-sm">
        Sent to {guest.first}.{" "}
        <Button variant="link" onClick={() => setSent(false)}>
          Undo
        </Button>
      </p>
    )
  }
  const notes = [props.draft && "Drafted by the AI", guest.language !== "English" && `${guest.first} writes in ${guest.language}`].filter(Boolean)
  return (
    <div className="space-y-2">
      {/* The draft is part of the key so the box picks up the new draft a decision produces. */}
      <Textarea key={props.draft ?? ""} rows={3} className="rounded-2xl text-sm" placeholder={`Write to ${guest.first}`} defaultValue={props.draft ?? ""} />
      <div className="flex items-center gap-3">
        <Button size="sm" variant="outline" onClick={() => setSent(true)}>
          Send on {guest.replyVia}
        </Button>
        <span className="text-xs text-muted-foreground">{notes.join(" · ")}</span>
      </div>
    </div>
  )
}

/**
 * The reply to the guest, pinned to the bottom of the case: one line until the person clicks into it.
 * A case is only done when the guest has been told, so this stays in the same place on every case.
 *
 * @param props.guests - The guests who can be written to.
 * @param props.draft - The reply the AI drafted, or the one a decision produced. Only used when there is one guest.
 */
export function ReplyDock(props: { readonly guests: ReadonlyArray<Guest>; readonly draft: string | null }) {
  const [open, setOpen] = useState(false)
  const [to, setTo] = useState(0)
  const guest = props.guests[to] ?? props.guests[0]
  if (!guest) return null
  const draft = props.guests.length === 1 ? props.draft : null
  const everyone = props.guests.map((g) => g.first).join(" or ")
  const channels = [...new Set(props.guests.map((g) => g.replyVia))].join(", ")

  return (
    <div className="sticky bottom-0 -mx-10 mt-auto border-t bg-card px-10 pt-3 pb-5">
      {!open ? (
        <button onClick={() => setOpen(true)} className="flex w-full items-center gap-3 rounded-full border px-4 py-2.5 text-left text-sm hover:border-foreground/30">
          <span className="min-w-0 flex-1 truncate text-muted-foreground">{draft ? clip(draft, 70) : `Write to ${everyone}`}</span>
          <span className="text-xs whitespace-nowrap text-muted-foreground">{draft ? "Draft ready" : channels}</span>
        </button>
      ) : (
        <div className="space-y-2">
          {props.guests.length > 1 && (
            <div className="flex gap-1">
              {props.guests.map((g, index) => (
                <Button key={g.name} size="xs" variant={index === to ? "default" : "ghost"} className={cn(index !== to && "text-muted-foreground")} onClick={() => setTo(index)}>
                  {g.first}
                </Button>
              ))}
            </div>
          )}
          <ReplyBox key={guest.name} guest={guest} draft={draft} />
        </div>
      )}
    </div>
  )
}
