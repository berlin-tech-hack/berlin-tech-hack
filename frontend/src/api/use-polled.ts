import { useEffect, useState } from "react"

/**
 * Keep a value fresh by asking the backend again every few seconds.
 * When the backend is offline the last good value stays, so the bundled snapshot still makes a full demo.
 *
 * @param load - Fetches the value. Must be a stable function, not one created during render.
 * @param initial - What to show before the first answer.
 * @param everyMs - How often to ask.
 * @returns The latest value the backend gave, and a function that asks again right now.
 */
export function usePolled<T>(
  load: (signal: AbortSignal) => Promise<T>,
  initial: T,
  everyMs = 3_000
): readonly [T, () => void] {
  const [value, setValue] = useState(initial)
  // Bumping the tick restarts the effect, which asks straight away.
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let loading = false
    const refresh = async () => {
      if (loading) return
      loading = true
      try {
        const next = await load(controller.signal)
        if (!controller.signal.aborted) setValue(next)
      } catch {
        // Offline or mid-restart: keep what is on screen.
      } finally {
        loading = false
      }
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), everyMs)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [load, everyMs, tick])
  return [value, () => setTick((t) => t + 1)]
}
