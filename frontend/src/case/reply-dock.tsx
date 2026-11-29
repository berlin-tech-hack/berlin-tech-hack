import { cn } from "cn"
import { useState } from "react"

import type { SmsOutcome } from "@/api/reply"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Textarea } from "@/components/ui/textarea"
import type { Guest } from "@/domain/case"

/** Sends a reply through the backend, optionally also as a text message. */
export type SendReply = (text: string, sms: boolean) => Promise<SmsOutcome | null>

type Saved = { readonly _tag: "Saved"; readonly texted: boolean; readonly sms: SmsOutcome | null }
type Sent = { readonly _tag: "Local" } | Saved

function smsLine(sent: Saved): string | null {
  if (!sent.texted) return null
  if (sent.sms?.sent) return `Texted to ${sent.sms.to}.`
  // The backend without SMS support reports nothing, which is simply "not texted".
  return sent.sms?.error ? `Text not sent: ${sent.sms.error}` : "Not texted."
}

function ReplyBox(props: { readonly guest: Guest; readonly draft: string | null; readonly onSend: SendReply | null }) {
  const { guest, onSend } = props
  const offered = props.draft ?? ""
  const [text, setText] = useState(offered)
  // What the box last took from outside: a new draft only replaces the text while the person has not changed it.
  const [base, setBase] = useState(offered)
  const [texted, setTexted] = useState(false)
  const [sending, setSending] = useState(false)
  const [failed, setFailed] = useState(false)
  const [sent, setSent] = useState<Sent | null>(null)
  if (offered !== base) {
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
    : [offered && "Drafted by the AI", guest.language !== "English" && `${guest.first} writes in ${guest.language}`].filter(Boolean)
  return (
    <div className="space-y-2">
      <Textarea rows={5} className="rounded-2xl bg-card text-sm" placeholder={`Write to ${guest.first}`} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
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
 * The reply to the guest, open at the top of the conversation: a case is only done when the guest has been told.
 *
 * @param props.guests - The guests who can be written to.
 * @param props.draft - The reply the AI drafted, or the one a decision produced. Only used when there is one guest.
 * @param props.onSend - Sends the reply through the backend, or null when the backend is offline and sending stays on screen.
 */
export function ReplyDock(props: { readonly guests: ReadonlyArray<Guest>; readonly draft: string | null; readonly onSend: SendReply | null }) {
  const [to, setTo] = useState(0)
  const guest = props.guests[to] ?? props.guests[0]
  if (!guest) return null
  const draft = props.guests.length === 1 ? props.draft : null

  return (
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
      <ReplyBox key={guest.name} guest={guest} draft={draft} onSend={props.onSend} />
    </div>
  )
}
