import { cn } from "cn"
import { useEffect, useState, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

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
        This is faster by phone. Call our guest line on{" "}
        <button
          className="font-medium underline"
          onClick={() => {
            setSeconds(0)
            setCall("calling")
          }}
        >
          {GUEST_LINE}
        </button>
        . Our assistant answers right away and stays with you until you are in.
      </Bubble>
      {call !== "idle" && (
        <div className="rounded-card bg-primary p-4 text-primary-foreground">
          <div className="text-xs opacity-70">
            Arbio guest line · {call === "calling" ? "calling" : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}
          </div>
          {call === "live" && (
            <p className="mt-2 text-sm">I can see the lock is not responding. There is a key box in the bike room. I am sending you the steps now.</p>
          )}
          <Button size="sm" className="mt-3 w-full bg-primary-foreground text-primary hover:bg-primary-foreground/85" onClick={() => setCall("idle")}>
            End call
          </Button>
        </div>
      )}
    </>
  )
}

/**
 * A stand-in for the guest's own app (Airbnb, Booking.com, WhatsApp), to show what our replies look like there:
 * plain text only, because guests never leave their platform's thread.
 */
export function GuestThread() {
  const [draft, setDraft] = useState("")
  const [sent, setSent] = useState<ReadonlyArray<string>>([])
  const send = () => {
    if (!draft.trim()) return
    setSent([...sent, draft.trim()])
    setDraft("")
  }
  return (
    <div className="flex justify-center">
      <div className="flex h-[640px] w-[360px] flex-col overflow-hidden rounded-card bg-tray ring-1 ring-border">
        <div className="bg-card px-4 py-3">
          <div className="text-sm font-medium">Arbio</div>
          <div className="text-xs text-muted-foreground">Airbnb messages · stand-in for the demo</div>
        </div>
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto p-3">
          <Bubble from="guest">Hi, what is the wifi password?</Bubble>
          <Bubble from="arbio">{"The wifi network is Kanalblick-12.\nThe password is:\nNeukoelln2020"}</Bubble>
          <Bubble from="arbio">No hot water today until about 16:00. The building is replacing the heating pump.</Bubble>
          <div className="mt-2 text-center text-xs text-muted-foreground">23:47</div>
          <Bubble from="guest">The door of the flat does not open. The keypad blinks red.</Bubble>
          <GuestLineCall />
          {sent.map((text, index) => (
            <Bubble key={`${index}:${text}`} from="guest">
              {text}
            </Bubble>
          ))}
        </div>
        <form
          className="flex gap-2 p-3 pt-0"
          onSubmit={(event) => {
            event.preventDefault()
            send()
          }}
        >
          <Input className="h-9 min-w-0 flex-1 rounded-full bg-card!" placeholder="Message" aria-label="Message" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <Button type="submit">Send</Button>
        </form>
      </div>
    </div>
  )
}
