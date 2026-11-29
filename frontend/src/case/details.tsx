import { cn } from "cn"
import { useState, type ReactNode } from "react"

import { guestNames, type Case } from "@/domain/case"

import { RulePill } from "./rule-pill"

function Pairs({ rows }: { readonly rows: ReadonlyArray<readonly [string, string]> }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label + value} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

// The booking rows come straight from the reservation, so the hand-written "Booking" fact is left out.
function bookingRows(c: Case): ReadonlyArray<readonly [string, string]> {
  const several = c.guests.length > 1
  const perGuest = c.guests.flatMap((g): ReadonlyArray<readonly [string, string]> => {
    const prefix = several ? `${g.first}: ` : ""
    return [
      [`${prefix}Booked on`, `${g.channel}, ${g.paid}`],
      [`${prefix}Stay`, `${g.stay}, ${g.stayState}`],
      [`${prefix}Guests`, g.party],
      ...(g.language !== "English" ? ([[`${prefix}Language`, g.language]] as const) : []),
      ...(g.note ? ([[`${prefix}Note`, g.note]] as const) : []),
    ]
  })
  return [...perGuest, ...c.facts.filter(([label]) => label !== "Booking")]
}

function Why({ c }: { readonly c: Case }) {
  const { why, steps, rule, sources } = c.reasoning
  return (
    <div className="space-y-2 text-sm">
      <p>{why}</p>
      {steps.length > 0 && (
        <ol className="list-decimal space-y-1 ps-5">
          {steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      {rule && <p className="text-muted-foreground">Rule: {rule}</p>}
      {sources.length > 0 && <p className="text-xs text-muted-foreground">Based on: {sources.join(" · ")}</p>}
    </div>
  )
}

function Related({ cases }: { readonly cases: ReadonlyArray<Case> }) {
  return (
    <div className="text-sm">
      {cases.map((other) => (
        <div key={other.id} className="flex gap-2 py-1">
          <span className="flex-1">{other.title}</span>
          <span className="text-muted-foreground">{guestNames(other)}</span>
        </div>
      ))}
    </div>
  )
}

function Section(props: { readonly title: string; readonly children: ReactNode }) {
  return (
    <section>
      <h3 className="label-mono mb-3">{props.title}</h3>
      {props.children}
    </section>
  )
}

/**
 * What staff look up now and then: the booking and other cases in the same flat, open and labelled,
 * and why the AI suggests the step behind one quiet link.
 *
 * @param props.c - The case.
 * @param props.related - The other open cases in the same flat.
 */
export function Details(props: { readonly c: Case; readonly related: ReadonlyArray<Case> }) {
  const [why, setWhy] = useState(false)
  return (
    <div className="space-y-8">
      <Section title="Booking and flat">
        <Pairs rows={bookingRows(props.c)} />
      </Section>
      {props.c.evidence.map((evidence) => (
        <Section key={evidence.ruleId + evidence.title} title="Found in the data">
          <div className="mb-2">
            <RulePill id={evidence.ruleId} />
          </div>
          <Pairs rows={evidence.facts} />
        </Section>
      ))}
      {props.related.length > 0 && (
        // Rules link cases across a building too, so these are not always in the same flat.
        <Section title="Linked cases">
          <Related cases={props.related} />
        </Section>
      )}
      <div className="text-sm">
        <button aria-expanded={why} className={cn("underline-offset-4 hover:underline", !why && "text-muted-foreground")} onClick={() => setWhy(!why)}>
          Why?
        </button>
        {why && (
          <div className="mt-4">
            <Why c={props.c} />
          </div>
        )}
      </div>
    </div>
  )
}
