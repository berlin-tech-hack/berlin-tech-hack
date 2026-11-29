import { useCallback } from "react"

import { loadCopilot } from "@/api/copilot"
import { usePolled } from "@/api/use-polled"
import { Button } from "@/components/ui/button"
import type { TeamKey } from "@/domain/case"

/**
 * The AI's live advice for the person who took over a case, beside the conversation.
 * It asks again every few seconds, so new call or chat turns show up without a reload.
 * Shows nothing when the backend has no advice for the case.
 *
 * @param props.caseId - The opened case.
 * @param props.teams - The teams' full names.
 * @param props.onUse - Called with the suggested reply when the person takes it into the reply box.
 */
export function CopilotPanel(props: {
  readonly caseId: string
  readonly teams: Record<TeamKey, string>
  readonly onUse: (reply: string) => void
}) {
  const { caseId } = props
  const load = useCallback((signal: AbortSignal) => loadCopilot(caseId, signal), [caseId])
  const [copilot] = usePolled(load, null)
  if (!copilot) return null
  const action = copilot.recommended_action
  const foreign = !["english", "en"].includes(copilot.language.toLowerCase())

  return (
    <section className="space-y-4 text-sm">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="label-mono">AI copilot</h3>
        {/* A quick fallback answer shows at once; the better one replaces it on a later poll. */}
        {copilot.pending && <span className="animate-pulse text-xs text-muted-foreground">Refining…</span>}
      </div>

      {copilot.tips.length > 0 && (
        <ul className="list-disc space-y-1 ps-4 marker:text-muted-foreground/60">
          {copilot.tips.slice(0, 3).map((tip) => (
            <li key={tip}>{tip}</li>
          ))}
        </ul>
      )}

      <div>
        <div className="mb-1 text-xs text-muted-foreground">Next move</div>
        <p>{action.text}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <span>{props.teams[action.team]}</span>
          {action.rule_id && (
            <span title="Playbook rule" className="rounded-full border px-2 py-0.5 font-mono text-[0.625rem] leading-none tracking-wider uppercase">
              {action.rule_id}
            </span>
          )}
        </div>
      </div>

      {copilot.looked_up_facts.length > 0 && (
        <div>
          <div className="mb-1 text-xs text-muted-foreground">Looked up</div>
          <dl className="space-y-1.5">
            {copilot.looked_up_facts.map((fact) => (
              <div key={fact.label + fact.value}>
                <dt className="inline text-muted-foreground">{fact.label} </dt>
                <dd className="inline">{fact.value}</dd>
                <div className="text-[0.6875rem] text-muted-foreground/70">{fact.source}</div>
              </div>
            ))}
          </dl>
        </div>
      )}

      {copilot.suggested_reply && (
        <div>
          <div className="mb-1 text-xs text-muted-foreground">Suggested reply{foreign && ` · in ${copilot.language}`}</div>
          {/* The clamp sits inside the padding: clamped on the bubble itself, the bottom padding shows half of the next line. */}
          <div className="rounded-2xl rounded-tl-md bg-muted px-3.5 py-2.5 leading-relaxed">
            <p className="line-clamp-4">{copilot.suggested_reply}</p>
          </div>
          <Button size="xs" variant="outline" className="mt-2" onClick={() => props.onUse(copilot.suggested_reply)}>
            Use this reply
          </Button>
        </div>
      )}
    </section>
  )
}
