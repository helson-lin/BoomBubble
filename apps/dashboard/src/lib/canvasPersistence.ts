export type CanvasPersistenceStatus =
  | "unsaved"
  | "saving"
  | "saved"
  | "failed"
  | "conflict"

export type CanvasServerRevision<T> = {
  graph: T
  revision: number
}

export type CanvasSaveRequest<T> = {
  projectId: string
  graph: T
  baseRevision: number
}

export type CanvasPersistenceAdapter<T> = {
  save(request: CanvasSaveRequest<T>): Promise<CanvasServerRevision<T>>
}

export type CanvasPersistenceSnapshot<T> = {
  projectId: string | null
  status: CanvasPersistenceStatus
  graph: T | null
  /** Exact serialized dirty graph, useful for lossless recovery checks. */
  graphJson: string | null
  baseRevision: number | null
  serverGraph: T | null
  serverRevision: number | null
  error: string | null
}

type DraftEnvelope = {
  projectId: string
  baseRevision: number
  graphJson: string
  updatedAt: number
}

type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">

export class CanvasPersistenceConflictError<T> extends Error {
  readonly server: CanvasServerRevision<T>

  constructor(server: CanvasServerRevision<T>, message = "Canvas revision conflict") {
    super(message)
    this.name = "CanvasPersistenceConflictError"
    this.server = server
  }
}

export type CanvasPersistenceOptions<T> = {
  adapter: CanvasPersistenceAdapter<T>
  storage?: StorageLike
  debounceMs?: number
  storagePrefix?: string
  now?: () => number
  /** Identify an empty server graph so bootstrap responses cannot erase recovery data. */
  isEmptyGraph?: (graph: T) => boolean
  /** False for read-only project members; server reads still reconcile normally. */
  writable?: boolean
}

const DEFAULT_STORAGE_PREFIX = "boombuble:canvas-draft:"

function cloneFromJson<T>(json: string): T {
  return JSON.parse(json) as T
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

/**
 * Project-isolated, conflict-safe persistence for a canvas graph.
 *
 * The controller deliberately knows nothing about React or the transport layer.
 * Callers provide the save adapter and subscribe to snapshots from their UI.
 */
export class CanvasPersistenceController<T> {
  private readonly adapter: CanvasPersistenceAdapter<T>
  private readonly storage?: StorageLike
  private readonly debounceMs: number
  private readonly storagePrefix: string
  private readonly now: () => number
  private readonly isEmptyGraph: (graph: T) => boolean
  private readonly listeners = new Set<(snapshot: CanvasPersistenceSnapshot<T>) => void>()
  private state: CanvasPersistenceSnapshot<T> = {
    projectId: null,
    status: "saved",
    graph: null,
    graphJson: null,
    baseRevision: null,
    serverGraph: null,
    serverRevision: null,
    error: null,
  }
  private timer: ReturnType<typeof setTimeout> | null = null
  private inFlight: Promise<void> | null = null
  private projectEpoch = 0
  private disposed = false
  private writable: boolean

  constructor(options: CanvasPersistenceOptions<T>) {
    this.adapter = options.adapter
    this.storage = options.storage
    this.debounceMs = options.debounceMs ?? 500
    this.storagePrefix = options.storagePrefix ?? DEFAULT_STORAGE_PREFIX
    this.now = options.now ?? Date.now
    this.writable = options.writable ?? true
    this.isEmptyGraph =
      options.isEmptyGraph ??
      ((graph: T) => {
        if (!graph || typeof graph !== "object") return false
        const candidate = graph as { nodes?: unknown; edges?: unknown }
        return (
          Array.isArray(candidate.nodes) &&
          Array.isArray(candidate.edges) &&
          candidate.nodes.length === 0 &&
          candidate.edges.length === 0
        )
      })
  }

  getSnapshot(): CanvasPersistenceSnapshot<T> {
    return this.state
  }

  subscribe(listener: (snapshot: CanvasPersistenceSnapshot<T>) => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** Change persistence capability without weakening the server permission boundary. */
  setWritable(writable: boolean): void {
    if (this.writable === writable) return
    this.writable = writable
    this.clearTimer()
    this.projectEpoch += 1
  }

  /** Open/reconcile a project after fetching its current authoritative head. */
  openProject(projectId: string, server: CanvasServerRevision<T>): void {
    this.clearTimer()
    this.projectEpoch += 1

    if (!this.writable) {
      this.replaceState(projectId, "saved", JSON.stringify(server.graph), server.revision)
      return
    }

    const draft = this.readDraft(projectId)
    const serverJson = JSON.stringify(server.graph)
    if (!draft) {
      this.replaceState(projectId, "saved", serverJson, server.revision)
      return
    }

    if (draft.graphJson === serverJson) {
      this.removeDraft(projectId)
      this.replaceState(projectId, "saved", serverJson, server.revision)
      return
    }

    if (draft.baseRevision === server.revision) {
      this.state = {
        projectId,
        status: "unsaved",
        graph: cloneFromJson<T>(draft.graphJson),
        graphJson: draft.graphJson,
        baseRevision: server.revision,
        serverGraph: null,
        serverRevision: null,
        error: null,
      }
      this.emit()
      this.scheduleSave()
      return
    }

    this.state = {
      projectId,
      status: "conflict",
      graph: cloneFromJson<T>(draft.graphJson),
      graphJson: draft.graphJson,
      baseRevision: draft.baseRevision,
      serverGraph: cloneFromJson<T>(serverJson),
      serverRevision: server.revision,
      error: "服务器画布已更新，请选择保留本地或加载服务器版本。",
    }
    this.emit()
  }

  /** Reconcile a refresh without ever replacing an unresolved local edit. */
  reconcileServer(
    projectId: string,
    server: CanvasServerRevision<T>,
    options: {
      preserveLocalOnEmpty?: boolean
      preserveLocalOnIncomplete?: boolean
      isIncompleteServerGraph?: (local: T, server: T) => boolean
    } = {},
  ): void {
    if (!this.writable) {
      this.openProject(projectId, server)
      return
    }
    if (this.state.projectId !== projectId) {
      this.openProject(projectId, server)
      return
    }
    // Refreshes can resolve out of order. Never let an older authoritative
    // response replace a graph that was already opened at a newer revision.
    if (
      this.state.baseRevision !== null &&
      server.revision < this.state.baseRevision
    ) {
      return
    }
    // A locally recovered graph can render before the first server refresh
    // completes. During bootstrap the API may briefly return an empty legacy
    // head at the same revision. Equal revisions should describe the same
    // graph, so never let that response erase an already-visible local graph.
    // A higher revision remains authoritative, preserving an intentional
    // server-side clear.
    if (
      this.state.status === "saved" &&
      this.state.graph !== null &&
      !this.isEmptyGraph(this.state.graph) &&
      ((this.isEmptyGraph(server.graph) &&
        (options.preserveLocalOnEmpty ||
          this.state.baseRevision === server.revision)) ||
        (options.preserveLocalOnIncomplete &&
          options.isIncompleteServerGraph?.(this.state.graph, server.graph)))
    ) {
      return
    }
    const serverJson = JSON.stringify(server.graph)
    const localJson = this.state.graphJson
    if (this.state.status === "saved" || !localJson) {
      this.removeDraft(projectId)
      this.replaceState(projectId, "saved", serverJson, server.revision)
      return
    }
    if (localJson === serverJson) {
      this.removeDraft(projectId)
      this.replaceState(projectId, "saved", serverJson, server.revision)
      return
    }
    if (this.state.baseRevision === server.revision) {
      if (this.state.status !== "saving") this.scheduleSave()
      return
    }
    this.state = {
      ...this.state,
      status: "conflict",
      serverGraph: cloneFromJson<T>(serverJson),
      serverRevision: server.revision,
      error: "服务器画布已更新，请选择保留本地或加载服务器版本。",
    }
    this.emit()
  }

  /** Accept a server head after an explicit user action such as restore. */
  acceptServer(projectId: string, server: CanvasServerRevision<T>): void {
    this.clearTimer()
    this.projectEpoch += 1
    const graphJson = JSON.stringify(server.graph)
    this.removeDraft(projectId)
    this.replaceState(projectId, "saved", graphJson, server.revision)
  }

  /**
   * Rebase a retained local edit onto a server-owned runtime revision.
   *
   * Generation results advance the authoritative canvas head, but they are
   * not competing user edits. The caller has already merged server runtime
   * fields into the local editable graph; persist that graph against the new
   * head without entering the manual conflict flow.
   */
  rebaseLocal(projectId: string, graph: T, serverRevision: number): void {
    if (!this.writable) return
    if (this.state.projectId !== projectId) {
      throw new Error("Open the project before rebasing its canvas")
    }
    this.clearTimer()
    this.projectEpoch += 1
    const graphJson = JSON.stringify(graph)
    this.state = {
      projectId,
      status: "unsaved",
      graph: cloneFromJson<T>(graphJson),
      graphJson,
      baseRevision: serverRevision,
      serverGraph: null,
      serverRevision: null,
      error: null,
    }
    this.writeDraft(projectId, serverRevision, graphJson)
    this.emit()
    this.scheduleSave()
  }

  /** Store the dirty graph synchronously before scheduling network persistence. */
  setGraph(graph: T): void {
    if (!this.writable) return
    const projectId = this.state.projectId
    const baseRevision = this.state.baseRevision
    if (!projectId || baseRevision === null) {
      throw new Error("Open a project before editing its canvas")
    }

    const graphJson = JSON.stringify(graph)
    if (this.state.status === "conflict") {
      this.state = {
        ...this.state,
        graph: cloneFromJson<T>(graphJson),
        graphJson,
      }
      this.writeDraft(projectId, baseRevision, graphJson)
      this.emit()
      return
    }
    this.state = {
      ...this.state,
      status: "unsaved",
      graph: cloneFromJson<T>(graphJson),
      graphJson,
      serverGraph: null,
      serverRevision: null,
      error: null,
    }
    this.writeDraft(projectId, baseRevision, graphJson)
    this.emit()
    this.scheduleSave()
  }

  /** Retry immediately; concurrent intents are drained serially. */
  retry(): Promise<void> {
    if (!this.writable) return Promise.resolve()
    if (this.state.status === "conflict") return Promise.resolve()
    this.clearTimer()
    return this.flush()
  }

  /** Resolve a conflict by discarding the local draft explicitly. */
  loadServer(): void {
    const { projectId, serverGraph, serverRevision } = this.state
    if (this.state.status !== "conflict" || !projectId || !serverGraph || serverRevision === null) {
      return
    }
    const graphJson = JSON.stringify(serverGraph)
    this.removeDraft(projectId)
    this.replaceState(projectId, "saved", graphJson, serverRevision)
  }

  /** Resolve a conflict by rebasing the untouched local bytes onto the server head. */
  keepLocal(): Promise<void> {
    if (!this.writable) return Promise.resolve()
    const { projectId, graphJson, serverRevision } = this.state
    if (this.state.status !== "conflict" || !projectId || !graphJson || serverRevision === null) {
      return Promise.resolve()
    }
    this.state = {
      ...this.state,
      status: "unsaved",
      baseRevision: serverRevision,
      serverGraph: null,
      serverRevision: null,
      error: null,
    }
    this.writeDraft(projectId, serverRevision, graphJson)
    this.emit()
    return this.retry()
  }

  dispose(): void {
    this.disposed = true
    this.projectEpoch += 1
    this.clearTimer()
    this.listeners.clear()
  }

  private scheduleSave(): void {
    if (!this.writable) return
    this.clearTimer()
    this.timer = setTimeout(() => {
      this.timer = null
      void this.flush()
    }, this.debounceMs)
  }

  private flush(): Promise<void> {
    if (!this.writable) return Promise.resolve()
    if (this.inFlight) return this.inFlight
    const epoch = this.projectEpoch
    const running = this.drain(epoch).finally(() => {
      if (this.inFlight !== running) return
      this.inFlight = null
      if (this.state.status === "unsaved") this.scheduleSave()
    })
    this.inFlight = running
    return running
  }

  private async drain(epoch: number): Promise<void> {
    while (
      !this.disposed &&
      this.writable &&
      epoch === this.projectEpoch &&
      this.state.status !== "conflict"
    ) {
      const { projectId, graphJson, baseRevision } = this.state
      if (!projectId || !graphJson || baseRevision === null || this.state.status === "saved") return

      const savingJson = graphJson
      const savingRevision = baseRevision
      this.state = { ...this.state, status: "saving", error: null }
      this.emit()

      try {
        const result = await this.adapter.save({
          projectId,
          graph: cloneFromJson<T>(savingJson),
          baseRevision: savingRevision,
        })
        if (this.disposed || epoch !== this.projectEpoch || projectId !== this.state.projectId) return

        if (this.state.graphJson === savingJson) {
          const resultJson = JSON.stringify(result.graph)
          this.removeDraft(projectId)
          this.replaceState(projectId, "saved", resultJson, result.revision)
          return
        }

        // An edit arrived during this save. Rebase it and immediately drain the
        // next intent without allowing overlapping requests.
        this.state = { ...this.state, status: "unsaved", baseRevision: result.revision }
        this.writeDraft(projectId, result.revision, this.state.graphJson!)
        this.emit()
      } catch (error) {
        if (this.disposed || epoch !== this.projectEpoch || projectId !== this.state.projectId) return
        if (error instanceof CanvasPersistenceConflictError) {
          this.state = {
            ...this.state,
            status: "conflict",
            serverGraph: cloneFromJson<T>(JSON.stringify(error.server.graph)),
            serverRevision: error.server.revision,
            error: error.message,
          }
        } else {
          this.state = { ...this.state, status: "failed", error: errorMessage(error) }
        }
        this.emit()
        return
      }
    }
  }

  private replaceState(
    projectId: string,
    status: CanvasPersistenceStatus,
    graphJson: string,
    revision: number,
  ): void {
    this.state = {
      projectId,
      status,
      graph: cloneFromJson<T>(graphJson),
      graphJson,
      baseRevision: revision,
      serverGraph: null,
      serverRevision: null,
      error: null,
    }
    this.emit()
  }

  private storageKey(projectId: string): string {
    return `${this.storagePrefix}${projectId}`
  }

  private readDraft(projectId: string): DraftEnvelope | null {
    const raw = this.storage?.getItem(this.storageKey(projectId))
    if (!raw) return null
    try {
      const draft = JSON.parse(raw) as DraftEnvelope
      if (
        draft.projectId !== projectId ||
        !Number.isInteger(draft.baseRevision) ||
        typeof draft.graphJson !== "string"
      ) {
        return null
      }
      JSON.parse(draft.graphJson)
      return draft
    } catch {
      return null
    }
  }

  private writeDraft(projectId: string, baseRevision: number, graphJson: string): void {
    this.storage?.setItem(
      this.storageKey(projectId),
      JSON.stringify({ projectId, baseRevision, graphJson, updatedAt: this.now() } satisfies DraftEnvelope),
    )
  }

  private removeDraft(projectId: string): void {
    this.storage?.removeItem(this.storageKey(projectId))
  }

  private clearTimer(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer)
      this.timer = null
    }
  }

  private emit(): void {
    for (const listener of this.listeners) listener(this.state)
  }
}
