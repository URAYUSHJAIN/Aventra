import { useCallback, useEffect, useRef, useState } from 'react'

// `retrying`: the error that a running reload tries to repair, so the message can stay in place with a busy button.
export type ResourceState<T> = { status: 'loading'; data?: T; retrying?: { error: string; cause?: unknown } } | { status: 'success'; data: T } | { status: 'error'; error: string; cause?: unknown; data?: T }

const LOADING = { status: 'loading' } as const

// Loads an API resource with loading / success / error states, cancels stale requests and supports manual reloads.
// `deps` identify the resource. A reload of the same resource keeps its data; another resource starts empty, so data never appears under the wrong name.
export function useApiResource<T>(load: (signal: AbortSignal, refresh: boolean) => Promise<T>, deps: readonly unknown[]) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const loader = useCallback(load, deps)
  const [held, setHeld] = useState<{ loader: typeof loader; state: ResourceState<T> }>({ loader, state: LOADING })
  const controllerRef = useRef<AbortController | null>(null)

  const run = useCallback((refresh: boolean) => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    const update = (next: (previous: ResourceState<T>) => ResourceState<T>) => { if (!controller.signal.aborted) setHeld((previous) => ({ loader, state: next(previous.loader === loader ? previous.state : LOADING) })) }
    update((previous) => ({ status: 'loading', data: previous.data, retrying: previous.status === 'error' ? { error: previous.error, cause: previous.cause } : previous.status === 'loading' ? previous.retrying : undefined }))
    loader(controller.signal, refresh)
      .then((data) => update(() => ({ status: 'success', data })))
      .catch((reason: unknown) => update((previous) => ({ status: 'error', error: reason instanceof Error ? reason.message : 'Something went wrong.', cause: reason, data: previous.data })))
  }, [loader])

  useEffect(() => { run(false); return () => controllerRef.current?.abort() }, [run])
  // Also covers the one render between a change of `deps` and the effect above.
  const state: ResourceState<T> = held.loader === loader ? held.state : LOADING
  return { state, reload: () => run(false), refresh: () => run(true) }
}
