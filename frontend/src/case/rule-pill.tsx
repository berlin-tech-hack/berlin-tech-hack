/**
 * The id of the rule or detector behind an automatic change, in the copilot's rule badge style.
 *
 * @param props.id - The rule id, for example "rule.guest_waiting_escalates".
 */
export function RulePill({ id }: { readonly id: string }) {
  return (
    <span title="Rule" className="rounded-full border px-2 py-0.5 font-mono text-[0.625rem] leading-none tracking-wider whitespace-nowrap text-muted-foreground uppercase">
      {id}
    </span>
  )
}
