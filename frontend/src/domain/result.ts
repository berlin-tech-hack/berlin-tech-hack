/** The outcome of an operation that can fail in a known way. */
export type Result<T, E extends Error> =
  | { readonly _tag: "ok"; readonly value: T }
  | { readonly _tag: "err"; readonly error: E }

/**
 * Wrap a success value.
 *
 * @param value - The value the operation produced.
 * @returns A successful result.
 */
export function ok<T>(value: T): Result<T, never> {
  return { _tag: "ok", value }
}

/**
 * Wrap a known failure.
 *
 * @param error - The failure the operation ended with.
 * @returns A failed result.
 */
export function err<E extends Error>(error: E): Result<never, E> {
  return { _tag: "err", error }
}

/**
 * Mark a branch the type system has already ruled out.
 *
 * @param unexpectedCase - The value that should have no remaining type.
 * @throws Always: reaching this is a defect.
 */
export function casesHandled(unexpectedCase: never): never {
  throw new Error(`Unhandled case: ${JSON.stringify(unexpectedCase)}`)
}
