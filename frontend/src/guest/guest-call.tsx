import { cn } from "cn"
import { Room, RoomEvent, Track, type RemoteParticipant } from "livekit-client"
import { useEffect, useRef, useState } from "react"

import { startVoiceCall } from "@/api/voice"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

type Caption = {
  readonly id: string
  readonly from: "guest" | "arbio"
  readonly text: string
}

/** One browser call with the phone agent, as the guest's phone shows it. */
export type CallView =
  | {
      readonly status: "connecting"
      readonly captions: ReadonlyArray<Caption>
      readonly micNote: string | null
    }
  | {
      readonly status: "live"
      readonly captions: ReadonlyArray<Caption>
      readonly micNote: string | null
      readonly since: number
    }
  | {
      readonly status: "failed" | "ended"
      readonly captions: ReadonlyArray<Caption>
      readonly reason: string
    }

// The worker usually joins within a few seconds; much longer means it is not running.
const AGENT_WAIT_MS = 20_000

function micProblem(error: unknown): string {
  const name = error instanceof Error ? error.name : ""
  if (name === "NotAllowedError")
    return "Microphone blocked by the browser, so the assistant cannot hear you. Type below instead."
  return "No microphone found, so the assistant cannot hear you. Type below instead."
}

/**
 * Start and end a real call to the LiveKit phone agent for one stay.
 *
 * The call starts from a click, not an effect: an effect would run twice in development and
 * dispatch the agent to two rooms.
 */
export function useGuestCall() {
  const [view, setView] = useState<CallView | null>(null)
  const room = useRef<Room | null>(null)
  const typed = useRef<(text: string) => void>(() => undefined)

  const hangUp = () => {
    const current = room.current
    room.current = null
    void current?.disconnect()
  }

  useEffect(() => hangUp, [])

  const start = async (reservationId: string) => {
    hangUp()
    let captions: ReadonlyArray<Caption> = []
    let micNote: string | null = null
    let since: number | null = null
    const call = new Room()
    room.current = call
    const current = () => room.current === call
    // Browsers only let a page play sound that a click asked for; by the time the agent's voice arrives the click is long over.
    void call.startAudio().catch(() => undefined)
    const show = () => {
      if (!current()) return
      setView(
        since === null
          ? { status: "connecting", captions, micNote }
          : { status: "live", captions, micNote, since }
      )
    }
    const stop = (status: "failed" | "ended", reason: string) => {
      if (!current()) return
      room.current = null
      void call.disconnect()
      setView({ status, captions, reason })
    }
    const caption = (line: Caption) => {
      captions = captions.some((c) => c.id === line.id)
        ? captions.map((c) => (c.id === line.id ? line : c))
        : [...captions, line]
      show()
    }
    const answered = (participant: RemoteParticipant) => {
      if (!participant.isAgent || since !== null) return
      since = Date.now()
      show()
    }
    typed.current = (text) =>
      caption({ id: `typed-${captions.length}`, from: "guest", text })
    show()

    call.registerTextStreamHandler("lk.transcription", (reader, sender) => {
      // The agent writes its own lines in pieces and re-sends the guest's whole line as speech recognition firms up.
      const id = reader.info.attributes?.["lk.segment_id"] ?? reader.info.id
      const from =
        sender.identity === call.localParticipant.identity ? "guest" : "arbio"
      void (async () => {
        let text = ""
        try {
          for await (const chunk of reader) {
            text += chunk
            caption({ id, from, text })
          }
        } catch {
          // Hanging up mid-sentence cuts the stream; the caption so far is all there is.
        }
      })()
    })
    // Remote tracks are gone by the time the room reports it disconnected, so the players are kept here.
    const players: HTMLMediaElement[] = []
    call.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio || !current()) return
      const audio = track.attach()
      audio.hidden = true
      document.body.append(audio)
      players.push(audio)
    })
    call.on(RoomEvent.ParticipantConnected, answered)
    call.on(RoomEvent.ParticipantDisconnected, (participant) => {
      if (participant.isAgent) stop("ended", "The assistant ended the call.")
    })
    call.on(RoomEvent.Disconnected, () => {
      players.forEach((audio) => audio.remove())
      stop("failed", "The call dropped.")
    })

    try {
      const token = await startVoiceCall(reservationId)
      if (!current()) return
      await call.connect(token.url, token.token)
      if (!current()) {
        void call.disconnect()
        return
      }
    } catch (error) {
      stop(
        "failed",
        `Could not start the call: ${error instanceof Error ? error.message : "the voice service did not answer."}`
      )
      return
    }
    call.remoteParticipants.forEach(answered)
    setTimeout(() => {
      if (since === null)
        stop(
          "failed",
          "The voice agent did not answer. Is the voice worker running?"
        )
    }, AGENT_WAIT_MS)
    try {
      await call.localParticipant.setMicrophoneEnabled(true)
    } catch (error) {
      // Listening and typing still work, which is how the call is tested without a microphone.
      micNote = micProblem(error)
      show()
    }
  }

  const say = async (text: string) => {
    const call = room.current
    if (!call) return
    try {
      await call.localParticipant.sendText(text, { topic: "lk.chat" })
    } catch {
      return
    }
    // The agent does not echo typed text as a transcription, so the phone shows it here.
    typed.current(text)
  }

  const close = () => {
    hangUp()
    setView(null)
  }

  return { view, start, say, close }
}

function Timer(props: { readonly since: number }) {
  const [now, setNow] = useState(props.since)
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(tick)
  }, [])
  const seconds = Math.max(0, Math.floor((now - props.since) / 1000))
  return (
    <>{`${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}</>
  )
}

/** The call screen inside the phone stand-in: who is speaking, what was said, a text fallback and End call. */
export function GuestCallPanel(props: {
  readonly view: CallView
  readonly onSay: (text: string) => Promise<void>
  readonly onClose: () => void
}) {
  const { view } = props
  const [draft, setDraft] = useState("")
  const end = useRef<HTMLDivElement>(null)
  const open = view.status === "connecting" || view.status === "live"

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" })
  }, [view.captions])

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-primary p-4 text-primary-foreground">
      <div className="text-xs opacity-70">
        Arbio guest line ·{" "}
        {view.status === "connecting" ? (
          "calling…"
        ) : view.status === "live" ? (
          <Timer since={view.since} />
        ) : view.status === "ended" ? (
          "call ended"
        ) : (
          "call failed"
        )}
      </div>
      <div className="mt-3 flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-3">
        {view.captions.map((line) => (
          <p
            key={line.id}
            className={cn("text-sm", line.from === "guest" && "opacity-70")}
          >
            <span className="mr-1 font-mono text-[0.6875rem] uppercase opacity-60">
              {line.from === "guest" ? "You" : "Arbio"}
            </span>
            {line.text}
          </p>
        ))}
        <div ref={end} />
      </div>
      {open && view.micNote && (
        <p className="mt-2 text-xs opacity-70">{view.micNote}</p>
      )}
      {!open && <p className="mt-2 text-sm">{view.reason}</p>}
      {view.status === "live" && (
        <form
          className="mt-3 flex gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            const text = draft.trim()
            if (!text) return
            setDraft("")
            void props.onSay(text)
          }}
        >
          <Input
            className="h-8 min-w-0 flex-1 rounded-full border-primary-foreground/30 bg-transparent! text-primary-foreground placeholder:text-primary-foreground/50"
            placeholder="Type instead of speaking"
            aria-label="Type to the assistant"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <Button
            size="sm"
            type="submit"
            variant="outline"
            className="h-8 border-primary-foreground/30 bg-transparent text-primary-foreground hover:bg-primary-foreground/10 hover:text-primary-foreground"
          >
            Say
          </Button>
        </form>
      )}
      <Button
        size="sm"
        className="mt-3 w-full bg-primary-foreground text-primary hover:bg-primary-foreground/85"
        onClick={props.onClose}
      >
        {open ? "End call" : "Close"}
      </Button>
    </div>
  )
}
