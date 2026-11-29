import { cn } from "cn"
import { useEffect, useRef, useState, type ReactNode } from "react"

import { loadChatReservations, sendChat, type ChatReservation } from "@/api/chat"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger } from "@/components/ui/select"

// Placeholder: the data pack has no number for the guest line.
const GUEST_LINE = "+49 30 0000 000"

function Bubble(props: { readonly from: "guest" | "arbio"; readonly children: ReactNode }) {
  return (
    <div
      className={cn(
        "max-w-[85%] rounded-2xl px-3 py-2 text-sm whitespace-pre-line",
        props.from === "guest" ? "self-end rounded-br-sm bg-primary text-primary-foreground" : "self-start rounded-bl-sm bg-card",
      )}
    >
      {props.children}
    </div>
  )
}

type CallState = "idle" | "calling" | "live"

// Guests cannot leave their platform's thread, so voice starts from a phone number in a text message.
// Tapping it here plays the call the way a phone would show it.
function GuestLineCall() {
  const [call, setCall] = useState<CallState>("idle")
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    if (call === "calling") {
      const connect = setTimeout(() => setCall("live"), 1500)
      return () => clearTimeout(connect)
    }
    if (call === "live") {
      const tick = setInterval(() => setSeconds((s) => s + 1), 1000)
      return () => clearInterval(tick)
    }
    return undefined
  }, [call])

  return (
    <>
      <Bubble from="arbio">
        If it is urgent, call our guest line on{" "}
        <button
          className="font-medium underline"
          onClick={() => {
            setSeconds(0)
            setCall("calling")
          }}
        >
          {GUEST_LINE}
        </button>
        . Our assistant answers right away and already has everything you wrote here.
      </Bubble>
      {call !== "idle" && (
        <div className="rounded-card bg-primary p-4 text-primary-foreground">
          <div className="text-xs opacity-70">
            Arbio guest line · {call === "calling" ? "calling" : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}
          </div>
          {call === "live" && <p className="mt-2 text-sm">Hello, this is Arbio. I can see your messages, so you do not need to explain anything again.</p>}
          <Button size="sm" className="mt-3 w-full bg-primary-foreground text-primary hover:bg-primary-foreground/85" onClick={() => setCall("idle")}>
            End call
          </Button>
        </div>
      )}
    </>
  )
}

type Line = { readonly from: "guest" | "arbio"; readonly text: string } | { readonly from: "handoff" }
type Conversation = { readonly reservationId: string | null; readonly threadId: string | null; readonly lines: ReadonlyArray<Line> }

// Kept outside the component so going to the board to show the new case and back keeps the thread on screen.
let kept: Conversation = { reservationId: null, threadId: null, lines: [] }

/**
 * A stand-in for the guest's own app (Airbnb, Booking.com), to show what our replies look like there:
 * plain text only, because guests never leave their platform's thread.
 */
export function GuestThread() {
  const [reservations, setReservations] = useState<ReadonlyArray<ChatReservation>>([])
  const [conversation, setConversationState] = useState<Conversation>(kept)
  const [draft, setDraft] = useState("")
  const [waiting, setWaiting] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  const setConversation = (next: Conversation) => {
    kept = next
    setConversationState(next)
  }

  useEffect(() => {
    const abort = new AbortController()
    loadChatReservations(abort.signal)
      .then((list) => {
        setReservations(list)
        if (!kept.reservationId && list[0]) setConversation({ reservationId: list[0].id, threadId: null, lines: [] })
      })
      .catch(() => undefined)
    return () => abort.abort()
  }, [])

  useEffect(() => {
    // Braces matter: newer browsers return a Promise from scrollIntoView, and React rejects an effect that returns one.
    end.current?.scrollIntoView({ block: "end" })
  }, [conversation.lines.length, waiting])

  const reservation = reservations.find((r) => r.id === conversation.reservationId)

  const send = async () => {
    const text = draft.trim()
    const reservationId = conversation.reservationId
    if (!text || !reservationId || waiting) return
    const asked: Conversation = { ...conversation, lines: [...conversation.lines, { from: "guest", text }] }
    setConversation(asked)
    setDraft("")
    setWaiting(true)
    try {
      const turn = await sendChat(reservationId, asked.threadId, text)
      const offered = asked.lines.some((line) => line.from === "handoff")
      const lines: ReadonlyArray<Line> = [...asked.lines, { from: "arbio", text: turn.reply }]
      setConversation({ reservationId, threadId: turn.thread_id, lines: turn.escalated && !offered ? [...lines, { from: "handoff" }] : lines })
    } catch {
      setConversation({ ...asked, lines: [...asked.lines, { from: "arbio", text: "Sorry, your message did not go through. Please send it again." }] })
    } finally {
      setWaiting(false)
    }
  }

  return (
    <div className="flex justify-center">
      <div className="flex h-[640px] w-[360px] flex-col overflow-hidden rounded-card bg-tray ring-1 ring-border">
        <div className="bg-card px-4 py-3">
          <div className="text-sm font-medium">Arbio</div>
          <div className="text-xs text-muted-foreground">{reservation?.channel ?? "Airbnb"} messages · stand-in for the demo</div>
          <Select
            value={conversation.reservationId}
            onValueChange={(id) => id && id !== conversation.reservationId && setConversation({ reservationId: id, threadId: null, lines: [] })}
          >
            <SelectTrigger aria-label="Guest thread" className="mt-2 h-auto! w-full py-1.5" disabled={waiting}>
              <span className="min-w-0 flex-1 truncate text-left text-xs">
                {reservation ? `${reservation.guest} · ${reservation.flat}` : "Loading guests…"}
              </span>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false} className="rounded-xl p-1">
              {reservations.map((r) => (
                <SelectItem key={r.id} value={r.id} className="rounded-lg py-1.5 pl-2.5">
                  <span>
                    <span className="block text-sm">{r.guest}</span>
                    <span className="block text-xs text-muted-foreground">
                      {r.flat} · {r.channel} · {r.language}
                    </span>
                  </span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto p-3">
          {conversation.lines.map((line, index) =>
            line.from === "handoff" ? (
              <GuestLineCall key={index} />
            ) : (
              <Bubble key={index} from={line.from}>
                {line.text}
              </Bubble>
            ),
          )}
          {waiting && (
            <div className="self-start rounded-2xl rounded-bl-sm bg-card px-3 py-2 text-sm text-muted-foreground" aria-label="Arbio is typing">
              <span className="animate-pulse">•••</span>
            </div>
          )}
          <div ref={end} />
        </div>
        <form
          className="flex gap-2 p-3 pt-0"
          onSubmit={(event) => {
            event.preventDefault()
            void send()
          }}
        >
          <Input className="h-9 min-w-0 flex-1 rounded-full bg-card!" placeholder="Message" aria-label="Message" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <Button type="submit" disabled={waiting || !conversation.reservationId}>
            Send
          </Button>
        </form>
      </div>
    </div>
  )
}
