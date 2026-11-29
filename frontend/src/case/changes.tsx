import type { RuleChange } from "@/domain/case"

import { RulePill } from "./rule-pill"

/**
 * What changed on the case by itself, newest first, each with the rule that did it and why.
 * Shows nothing when no rule or detector has touched the case.
 *
 * @param props.changes - The case's rule changes, oldest first.
 */
export function Changes({ changes }: { readonly changes: ReadonlyArray<RuleChange> }) {
  if (changes.length === 0) return null
  return (
    <section>
      <h3 className="label-mono mb-3">Why this changed</h3>
      <ul className="space-y-3 text-sm">
        {changes.toReversed().map((change, index) => (
          <li key={`${change.ruleId}:${change.at}:${index}`} className="grid grid-cols-[4.75rem_1fr] gap-x-4">
            <span className="pt-0.5 text-xs whitespace-nowrap text-muted-foreground">{change.at}</span>
            <div className="space-y-1">
              <RulePill id={change.ruleId} />
              <p className="leading-relaxed">{change.text}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
