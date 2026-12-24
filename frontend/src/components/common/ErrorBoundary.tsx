import { Component, type ReactNode } from 'react'
import { ErrorState } from '../intelligence/StateViews'

type Props = { children: ReactNode; message?: string; resetKey?: unknown; onRetry?: () => void; fallback?: (retry: () => void) => ReactNode }

/**
 * Contains an error thrown while rendering, so one broken panel does not blank the site. Shows the usual error state with a retry.
 * It starts again when `resetKey` changes (give it the ID of what is shown) and on browser navigation.
 */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidMount() { window.addEventListener('popstate', this.reset); window.addEventListener('hashchange', this.reset) }
  componentDidUpdate(previous: Props) { if (previous.resetKey !== this.props.resetKey) this.reset() }
  componentWillUnmount() { window.removeEventListener('popstate', this.reset); window.removeEventListener('hashchange', this.reset) }
  reset = () => { if (this.state.failed) this.setState({ failed: false }) }
  retry = () => { this.props.onRetry?.(); this.reset() }
  render() {
    if (!this.state.failed) return this.props.children
    return this.props.fallback?.(this.retry) ?? <ErrorState message={this.props.message ?? 'This part of the page could not be shown.'} onRetry={this.retry} />
  }
}
