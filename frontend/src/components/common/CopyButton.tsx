import { useEffect, useRef, useState } from 'react'
import { Check, Copy } from 'lucide-react'

const SHOWN_MS = 2_000

/** Both labels are in the page and only one is visible, so the button keeps its width and its neighbours do not move. */
export function SwapLabel({ on, idle, done }: { on: boolean; idle: string; done: string }) {
  return <span className="swap-label"><span className={on ? 'is-off' : undefined} aria-hidden={on}>{idle}</span><span className={on ? undefined : 'is-off'} aria-hidden={!on}>{done}</span></span>
}

// Copies a text. The clipboard exists only on HTTPS and localhost: elsewhere the text is shown selected, ready for Ctrl+C.
export function CopyButton({ text, label, className = 'chip-button' }: { text: string; label: string; className?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (state === 'failed') { field.current?.focus(); field.current?.select() }
    if (state !== 'copied') return
    const timer = setTimeout(() => setState('idle'), SHOWN_MS)
    return () => clearTimeout(timer)
  }, [state])
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setState('copied') } catch { setState('failed') }
  }
  return <span className="copy">
    <button type="button" className={`${className}${state === 'copied' ? ' is-done' : ''}`} onClick={() => void copy()}>{state === 'copied' ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />} <SwapLabel on={state === 'copied'} idle={label} done="Copied" /></button>
    {state === 'failed' && <input ref={field} className="copy-field" readOnly value={text} aria-label="Text to copy" onFocus={(e) => e.currentTarget.select()} />}
    <span role="status" className={state === 'failed' ? 'copy-note' : 'sr-only'}>{state === 'copied' ? 'Copied.' : state === 'failed' ? 'Could not copy. Copy the selected text.' : ''}</span>
  </span>
}
