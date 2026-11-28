import { cn } from "cn"

import { Checkbox } from "@/components/ui/checkbox"
import type { Task, TeamKey } from "@/domain/case"

function byTeam(tasks: ReadonlyArray<Task>): ReadonlyArray<{ readonly team: TeamKey; readonly tasks: ReadonlyArray<Task> }> {
  const order = [...new Set(tasks.map((t) => t.team))]
  return order.map((team) => ({ team, tasks: tasks.filter((t) => t.team === team) }))
}

/**
 * Who is doing what on a case: a checklist grouped by team, so each person finds their own part.
 *
 * @param props.tasks - The case's tasks, as they stand after any decision.
 * @param props.teams - The teams' full names.
 */
export function Todos(props: { readonly tasks: ReadonlyArray<Task>; readonly teams: Record<TeamKey, string> }) {
  if (props.tasks.length === 0) return null
  return (
    <section className="space-y-5 text-sm">
      {byTeam(props.tasks).map((group) => (
        <div key={group.team}>
          <h3 className="label-mono mb-2">{props.teams[group.team]}</h3>
          {group.tasks.map((task) => (
            // The state is part of the key so a task ticked by a decision shows as ticked without wiring every box to the store.
            <label key={`${task.text}:${task.state}`} className="flex items-start gap-3 py-1.5">
              <Checkbox className="mt-0.5" defaultChecked={task.state === "done"} />
              <span className="flex-1">
                <span className={cn(task.state === "done" && "text-muted-foreground line-through")}>{task.text}</span>
                {task.by && <span className="ms-1.5 text-xs text-muted-foreground">{task.by}</span>}
              </span>
            </label>
          ))}
        </div>
      ))}
    </section>
  )
}
