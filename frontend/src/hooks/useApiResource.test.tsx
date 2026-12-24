import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useApiResource } from './useApiResource'

afterEach(cleanup)

type Answer = { resolve: (value: string) => void; reject: (reason: Error) => void }

function setup() {
  const answers: Record<string, Answer[]> = {}
  const seen: string[] = []
  const load = (id: string) => new Promise<string>((resolve, reject) => { (answers[id] ??= []).push({ resolve, reject }) })
  function Probe({ id }: { id: string }) {
    const { state, reload } = useApiResource(() => load(id), [id])
    seen.push(`${id}:${state.data ?? 'none'}`)
    return <><p>{state.status} · {state.data ?? 'no data'}</p><button type="button" onClick={reload}>Reload</button></>
  }
  return { answers, seen, Probe }
}

describe('useApiResource', () => {
  it('drops the data of the old resource when the resource changes, also when the new one fails', async () => {
    const { answers, seen, Probe } = setup()
    const view = render(<Probe id="A" />)
    answers.A[0].resolve('Bitcoin')
    await screen.findByText('success · Bitcoin')
    view.rerender(<Probe id="B" />)
    expect(screen.getByText('loading · no data')).toBeTruthy()
    answers.B[0].reject(new Error('no key'))
    expect(await screen.findByText('error · no data')).toBeTruthy()
    expect(seen).not.toContain('B:Bitcoin')      // not even for one render
  })

  it('keeps the data while the same resource reloads and when that reload fails', async () => {
    const { answers, Probe } = setup()
    render(<Probe id="A" />)
    answers.A[0].resolve('Bitcoin')
    await screen.findByText('success · Bitcoin')
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }))
    expect(screen.getByText('loading · Bitcoin')).toBeTruthy()
    answers.A[1].reject(new Error('offline'))
    expect(await screen.findByText('error · Bitcoin')).toBeTruthy()
  })

  it('remembers the error while a retry of the same resource runs', async () => {
    let fail = true
    function Probe() {
      const { state, reload } = useApiResource(() => (fail ? Promise.reject(new Error('offline')) : new Promise<string>(() => {})), [])
      return <><p>{state.status} · {state.status === 'loading' ? state.retrying?.error ?? 'first try' : ''}</p><button type="button" onClick={reload}>Reload</button></>
    }
    render(<Probe />)
    expect(screen.getByText('loading · first try')).toBeTruthy()
    await screen.findByText('error ·')
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }))
    expect(screen.getByText('loading · offline')).toBeTruthy()
  })

  it('ignores a late answer for the old resource', async () => {
    const { answers, Probe } = setup()
    const view = render(<Probe id="A" />)
    view.rerender(<Probe id="B" />)
    answers.A[0].resolve('Bitcoin')
    answers.B[0].resolve('Rupee')
    expect(await screen.findByText('success · Rupee')).toBeTruthy()
  })
})
