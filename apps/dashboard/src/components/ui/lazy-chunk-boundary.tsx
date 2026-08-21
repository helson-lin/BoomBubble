import { Component, type ErrorInfo, type ReactNode } from "react"

/** Keep a failed optional bundle from replacing the whole application. */
export class LazyChunkBoundary extends Component<
  { children: ReactNode; label: string; className?: string },
  { error: Error | null }
> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[LazyChunkBoundary:${this.props.label}]`, error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div
        role="alert"
        className={
          this.props.className ||
          "flex h-full min-h-24 flex-col items-center justify-center gap-2 px-4 text-center"
        }
      >
        <p className="text-xs font-medium text-foreground">
          {this.props.label}载入失败，其他画布功能仍可使用
        </p>
        <button
          type="button"
          className="rounded-md border border-border bg-card px-3 py-1 text-[11px] text-muted-foreground transition hover:bg-accent hover:text-accent-foreground"
          onClick={() => window.location.reload()}
        >
          刷新重试
        </button>
      </div>
    )
  }
}
