import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { Call, NextStep } from "@/domain/case"
import type { Decision } from "@/domain/decision"

function lowerFirst(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1)
}

// The person makes the call themselves, so the tool hands them the number and the facts, then asks what was agreed.
function CallSheet(props: {
  readonly call: Call
  readonly hasAlt: boolean
  readonly onSave: (time: string | null) => void
  readonly onCannot: () => void
  readonly onBack: () => void
}) {
  const [time, setTime] = useState("")
  return (
    <div className="space-y-4">
      <div>
        <div className="text-xl">{props.call.phone}</div>
        <div className="text-sm text-muted-foreground">
          {props.call.name} · speaks {props.call.speaks}
        </div>
      </div>
      <ul className="max-w-prose list-disc space-y-1 ps-5 text-sm">
        {props.call.say.map((point) => (
          <li key={point}>{point}</li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="agreed-time">Visit today at</label>
        <Input id="agreed-time" className="h-8 w-24 rounded-full" placeholder="16:00" value={time} onChange={(e) => setTime(e.target.value)} />
        <Button size="sm" onClick={() => props.onSave(time.trim() || null)}>
          Save
        </Button>
        {props.hasAlt && (
          <Button variant="link" className="ms-2" onClick={props.onCannot}>
            They cannot come today
          </Button>
        )}
        <Button variant="link" className="ms-auto" onClick={props.onBack}>
          Back
        </Button>
      </div>
    </div>
  )
}

/**
 * The one step the case is waiting for: a sentence that makes it a decision, then the two ways to decide.
 *
 * @param props.next - The case's next step.
 * @param props.decision - The decision already taken, or null.
 * @param props.onDecide - Called with the decision when the person takes one.
 * @param props.onUndo - Called when the person takes the decision back.
 */
export function DecisionBlock(props: {
  readonly next: NextStep
  readonly decision: Decision | null
  readonly onDecide: (decision: Decision) => void
  readonly onUndo: () => void
}) {
  const [calling, setCalling] = useState(false)
  const { next, decision } = props

  if (next._tag === "Automatic") {
    return <p className="text-sm text-muted-foreground">The AI is on it: {lowerFirst(next.label)}</p>
  }

  if (decision) {
    return (
      <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
        {decision.way === "main" && next.call ? (
          <span>
            <span className="font-medium">You called {next.call.name}.</span>
            {decision.time && ` Visit today at ${decision.time}.`}
          </span>
        ) : (
          <span>
            <span className="font-medium">Done:</span> {decision.way === "main" ? next.main.label : next.alt?.label}
          </span>
        )}
        <Button
          variant="link"
          onClick={() => {
            setCalling(false)
            props.onUndo()
          }}
        >
          Undo
        </Button>
      </p>
    )
  }

  if (calling && next.call) {
    return (
      <CallSheet
        call={next.call}
        hasAlt={next.alt !== null}
        onSave={(time) => props.onDecide({ way: "main", time })}
        onCannot={() => props.onDecide({ way: "alt", time: null })}
        onBack={() => setCalling(false)}
      />
    )
  }

  return (
    <div className="space-y-4">
      <p className="max-w-prose text-sm">{next.sentence}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => (next.call ? setCalling(true) : props.onDecide({ way: "main", time: null }))}>{next.main.short}</Button>
        {next.alt && (
          <Button variant="ghost" onClick={() => props.onDecide({ way: "alt", time: null })}>
            {next.alt.short}
          </Button>
        )}
      </div>
    </div>
  )
}
