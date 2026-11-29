import { cn } from "cn"

import { Checkbox } from "@/components/ui/checkbox"
import type { Task, TeamKey } from "@/domain/case"

import { RulePill } from "./rule-pill"

function byTeam(tasks: ReadonlyArray<Task>): ReadonlyArray<{ readonly team: TeamKey; readonly tasks: ReadonlyArray<Task> }> {
  const order = [...new Set(tasks.map((t) => t.team))]
  return order.map((team) => ({ team, tasks: tasks.filter((t) => t.team === team) }))
}

/**
 * Who is doing what on a case: a checklist grouped by team, so each person finds their own part.
 *
 * @param props.tasks - The case's tasks, as they stand after any decision.
 * @param props.teams - The teams' full names.
 * @param props.onTick - Saves a task as done or open again, or null when ticks are not saved.
 */
export function Todos(props: {
  readonly tasks: ReadonlyArray<Task>
  readonly teams: Record<TeamKey, string>
  readonly onTick: ((taskId: string, done: boolean) => void) | null
}) {
  const { onTick } = props
  if (props.tasks.length === 0) return null
  return (
    <section className="space-y-5 text-sm">
      {byTeam(props.tasks).map((group) => (
        <div key={group.team}>
          <h3 className="label-mono mb-2">{props.teams[group.team]}</h3>
          {group.tasks.map((task) => {
            const { id } = task
            // A saved task shows what the backend holds; any other box only changes on screen.
            const box =
              onTick && id !== null
                ? { checked: task.state === "done", onCheckedChange: (checked: boolean) => onTick(id, checked) }
                : { defaultChecked: task.state === "done" }
            return (
              // The state is part of the key so a task ticked by a decision shows as ticked without wiring every box to the store.
              <label key={`${task.text}:${task.state}`} className="flex items-start gap-3 py-1.5">
                <Checkbox className="mt-0.5" {...box} />
                <span className="flex-1">
                  <span className={cn(task.state === "done" && "text-muted-foreground line-through")}>{task.text}</span>
                  {task.by && <span className="ms-1.5 text-xs text-muted-foreground">{task.by}</span>}
                  {task.ruleId && (
                    <span className="mt-1 block">
                      <RulePill id={task.ruleId} />
                    </span>
                  )}
                </span>
              </label>
            )
          })}
        </div>
      ))}
    </section>
  )
}
