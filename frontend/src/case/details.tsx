import { cn } from "cn"
import { useState } from "react"

import { guestNames, type Case } from "@/domain/case"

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
    <div className="space-y-3 text-sm">
      <p>{why}</p>
      {steps.length > 0 && (
        <ol className="list-decimal space-y-1 ps-5">
          {steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      {c.evidence.map((evidence) => (
        <Pairs key={evidence.ruleId + evidence.title} rows={evidence.facts} />
      ))}
      {c.changes.length > 0 && (
        <ul className="space-y-1">
          {c.changes.toReversed().map((change, index) => (
            <li key={`${change.ruleId}:${change.at}:${index}`}>
              <span className="text-muted-foreground tabular-nums">{change.at}</span> {change.text}
            </li>
          ))}
        </ul>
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

type Open = "why" | "booking" | "related"

/**
 * What staff look up now and then, each behind one quiet link: why the AI suggests the step,
 * the booking and flat, and other cases linked to this one.
 *
 * @param props.c - The case.
 * @param props.related - The other open cases in the same flat or building.
 */
export function Details(props: { readonly c: Case; readonly related: ReadonlyArray<Case> }) {
  const [open, setOpen] = useState<Open | null>(null)
  const links: ReadonlyArray<readonly [Open, string]> = [
    ["why", "Why?"],
    ["booking", "Booking and flat"],
    ...(props.related.length > 0 ? ([["related", `Linked cases (${props.related.length})`]] as const) : []),
  ]
  return (
    <div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        {links.map(([id, label]) => (
          <button
            key={id}
            aria-expanded={open === id}
            className={cn("underline-offset-4 hover:underline", open !== id && "text-muted-foreground")}
            onClick={() => setOpen(open === id ? null : id)}
          >
            {label}
          </button>
        ))}
      </div>
      {open && (
        <div className="mt-4 max-w-prose">
          {open === "why" && <Why c={props.c} />}
          {open === "booking" && <Pairs rows={bookingRows(props.c)} />}
          {open === "related" && <Related cases={props.related} />}
        </div>
      )}
    </div>
  )
}
