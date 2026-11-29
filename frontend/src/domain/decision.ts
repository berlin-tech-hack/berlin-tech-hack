import type { Aftermath, Case, Outcome, Task } from "./case"

/** What a person decided on a case. */
export type Decision = {
  readonly way: "main" | "alt"
  /** The time agreed on a call, when the decision involved one. */
  readonly time: string | null
}

/** The effects of a decision, with the agreed time filled in. */
export type Effects = Outcome & { readonly status: string }

// A missing time drops the words around it instead of leaving a gap: "Visit today at {time}." becomes "Visit today."
function fill(text: string, time: string | null): string {
  return text.replace(/ at \{time\}| \{time\}/g, (match) => (time ? match.replace("{time}", time) : ""))
}

/**
 * Work out what a decision sets in motion on a case.
 *
 * @param aftermath - What the case says follows from its decision.
 * @param decision - The decision taken.
 * @returns The status, activity line, follow-up task and reply draft to show.
 */
export function effects(aftermath: Aftermath, decision: Decision): Effects {
  const outcome = aftermath[decision.way]
  return {
    status: aftermath.status,
    activity: fill(outcome.activity, decision.time),
    task: fill(outcome.task, decision.time),
    reply: fill(outcome.reply, decision.time),
  }
}

/**
 * List a case's tasks as they stand after a decision: the task it completes is done, and its follow-up is added.
 *
 * @param c - The case.
 * @param decision - The decision taken, or null when none has been.
 * @returns The tasks to show, in order.
 */
export function tasksAfter(c: Case, decision: Decision | null): ReadonlyArray<Task> {
  if (!decision || c.next._tag !== "Decision" || !c.next.aftermath) return c.tasks
  const aftermath = c.next.aftermath
  const done = c.tasks.map((task) =>
    task.text === aftermath.completes ? { ...task, state: "done" as const, by: "you, just now" } : task,
  )
  const followUp: Task = {
    id: null,
    team: aftermath.team,
    text: effects(aftermath, decision).task,
    state: "open",
    by: null,
    handledByAi: false,
    ruleId: null,
  }
  return [...done, followUp]
}
