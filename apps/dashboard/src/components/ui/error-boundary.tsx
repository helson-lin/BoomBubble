import { Component, type ErrorInfo, type ReactNode } from "react"

/**
 * Last-resort UI guard: a render crash must show a recoverable error panel,
 * never a black screen (React unmounts the whole tree without a boundary).
 */
export class ErrorBoundary extends Component<
  { children: ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[ErrorBoundary]", error, info.componentStack)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex h-svh w-full flex-col items-center justify-center gap-3 bg-background px-6 text-center">
          <p className="text-sm font-semibold text-foreground">界面渲染出错</p>
          <p className="max-w-md break-all font-mono text-[11px] leading-relaxed text-muted-foreground">
            {String(this.state.error.message || this.state.error)}
          </p>
          <button
            type="button"
            onClick={() => {
              this.setState({ error: null })
              window.location.reload()
            }}
            className="rounded-md border border-border bg-card px-4 py-1.5 text-xs text-foreground transition hover:bg-accent hover:text-accent-foreground"
          >
            刷新重试
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
