import { cn } from "cn"
import { useState } from "react"

import type { SmsOutcome } from "@/api/reply"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Textarea } from "@/components/ui/textarea"
import type { Guest } from "@/domain/case"

/** A reply taken from the copilot. `n` grows with every click, so taking the same reply again still lands in the box. */
export type Picked = { readonly text: string; readonly n: number }

/** Sends a reply through the backend, optionally also as a text message. */
export type SendReply = (text: string, sms: boolean) => Promise<SmsOutcome | null>

type Saved = { readonly _tag: "Saved"; readonly texted: boolean; readonly sms: SmsOutcome | null }
type Sent = { readonly _tag: "Local" } | Saved

function clip(text: string, length: number): string {
  return text.length > length ? `${text.slice(0, length).trimEnd()}…` : text
}

function smsLine(sent: Saved): string | null {
  if (!sent.texted) return null
  if (sent.sms?.sent) return `Texted to ${sent.sms.to}.`
  // The backend without SMS support reports nothing, which is simply "not texted".
  return sent.sms?.error ? `Text not sent: ${sent.sms.error}` : "Not texted."
}

function ReplyBox(props: { readonly guest: Guest; readonly draft: string | null; readonly picked: Picked | null; readonly onSend: SendReply | null }) {
  const { guest, picked, onSend } = props
  const offered = picked?.text ?? props.draft ?? ""
  const [text, setText] = useState(offered)
  // What the box last took from outside: a new draft only replaces the text while the person has not changed it.
  const [base, setBase] = useState(offered)
  const [taken, setTaken] = useState(picked?.n ?? 0)
  const [texted, setTexted] = useState(false)
  const [sending, setSending] = useState(false)
  const [failed, setFailed] = useState(false)
  const [sent, setSent] = useState<Sent | null>(null)
  if (picked && picked.n !== taken) {
    setTaken(picked.n)
    setText(picked.text)
    setBase(picked.text)
    setSent(null)
  } else if (offered !== base) {
    setBase(offered)
    if (text === base) setText(offered)
  }

  if (sent?._tag === "Local") {
    return (
      <p className="text-sm">
        Sent to {guest.first}.{" "}
        <Button variant="link" onClick={() => setSent(null)}>
          Undo
        </Button>
      </p>
    )
  }
  if (sent) {
    return (
      <p className="text-sm">
        Sent to {guest.first}. <span className="text-muted-foreground">{smsLine(sent)}</span>{" "}
        <Button
          variant="link"
          onClick={() => {
            setSent(null)
            setText("")
          }}
        >
          Write another
        </Button>
      </p>
    )
  }

  const send = async () => {
    if (!onSend) return setSent({ _tag: "Local" })
    setSending(true)
    setFailed(false)
    try {
      const sms = await onSend(text.trim(), texted)
      setSent({ _tag: "Saved", texted, sms })
    } catch {
      setFailed(true)
    } finally {
      setSending(false)
    }
  }
  const notes = failed
    ? ["Not sent, try again"]
    : [offered && (picked ? "From the copilot" : "Drafted by the AI"), guest.language !== "English" && `${guest.first} writes in ${guest.language}`].filter(Boolean)
  return (
    <div className="space-y-2">
      <Textarea rows={3} className="rounded-2xl text-sm" placeholder={`Write to ${guest.first}`} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex items-center gap-3">
        <Button size="sm" variant="outline" disabled={sending || !text.trim()} onClick={() => void send()}>
          {sending ? "Sending…" : `Send on ${guest.replyVia}`}
        </Button>
        {onSend && (
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            <Checkbox checked={texted} onCheckedChange={setTexted} />
            Also text the guest
          </label>
        )}
        <span className={cn("text-xs text-muted-foreground", failed && "text-destructive")}>{notes.join(" · ")}</span>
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
 * @param props.picked - The copilot reply the person took; it wins over the draft and opens the box.
 * @param props.onSend - Sends the reply through the backend, or null when the backend is offline and sending stays on screen.
 */
export function ReplyDock(props: {
  readonly guests: ReadonlyArray<Guest>
  readonly draft: string | null
  readonly picked: Picked | null
  readonly onSend: SendReply | null
}) {
  const [open, setOpen] = useState(false)
  const [to, setTo] = useState(0)
  const guest = props.guests[to] ?? props.guests[0]
  if (!guest) return null
  const draft = props.guests.length === 1 ? props.draft : null
  const everyone = props.guests.map((g) => g.first).join(" or ")
  const channels = [...new Set(props.guests.map((g) => g.replyVia))].join(", ")

  return (
    <div className="sticky bottom-0 -mx-10 mt-auto border-t bg-card px-10 pt-3 pb-5">
      {!open && !props.picked ? (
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
          <ReplyBox key={guest.name} guest={guest} draft={draft} picked={props.picked} onSend={props.onSend} />
        </div>
      )}
    </div>
  )
}
