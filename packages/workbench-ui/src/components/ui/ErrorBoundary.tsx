import { Component, type ErrorInfo, type ReactNode } from "react";

import { tStatic } from "../../lib/i18n";

export interface ErrorBoundaryProps {
  children: ReactNode;
  /** Shown when a subtree throws. Receives the message and a reset callback. */
  fallback?: (error: string, reset: () => void) => ReactNode;
  /** Changing this value (e.g. the route) resets the boundary automatically. */
  resetKey?: string;
  title?: string;
}

interface State {
  error: string | null;
}

/**
 * Keeps one broken surface from taking the whole workbench down.
 *
 * A page that throws while rendering (bad host payload, unexpected shape) shows
 * an inline explanation with a retry instead of a blank window; navigating to
 * another route resets the boundary through `resetKey`.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: unknown): State {
    return { error: error instanceof Error ? error.message : String(error) };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Local-only diagnostics; never sends data anywhere.
    console.error("[workbench] surface crashed", error, info.componentStack);
  }

  componentDidUpdate(previous: ErrorBoundaryProps): void {
    if (this.state.error && previous.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  private reset = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    if (this.state.error === null) return this.props.children;

    if (this.props.fallback) {
      return this.props.fallback(this.state.error, this.reset);
    }

    return (
      <div className="rf-error-boundary" role="alert">
        <span className="rf-error-icon" aria-hidden="true">!</span>
        <div className="rf-error-body">
          <strong>{this.props.title ?? tStatic("eb.title")}</strong>
          <p className="mono">{this.state.error}</p>
          <p>{tStatic("eb.msg")}</p>
        </div>
        <button type="button" className="rf-error-retry" onClick={this.reset}>
          {tStatic("eb.retry")}
        </button>
      </div>
    );
  }
}

export default ErrorBoundary;
