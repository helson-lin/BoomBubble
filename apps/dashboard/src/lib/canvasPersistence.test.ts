import { afterEach, describe, expect, it, vi } from "vitest"

import {
  CanvasPersistenceConflictError,
  CanvasPersistenceController,
  type CanvasSaveRequest,
  type CanvasServerRevision,
} from "./canvasPersistence"

type Graph = { nodes: { id: string; prompt?: string }[]; edges: unknown[] }

const server = (id: string, revision: number): CanvasServerRevision<Graph> => ({
  graph: { nodes: [{ id }], edges: [] },
  revision,
})

function memoryStorage(): Storage {
  const values = new Map<string, string>()
  return {
    get length() {
      return values.size
    },
    clear: () => values.clear(),
    getItem: (key) => values.get(key) ?? null,
    key: (index) => [...values.keys()][index] ?? null,
    removeItem: (key) => void values.delete(key),
    setItem: (key, value) => void values.set(key, value),
  }
}

const deferred = <T,>() => {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((ok, fail) => {
    resolve = ok
    reject = fail
  })
  return { promise, resolve, reject }
}

afterEach(() => {
  vi.useRealTimers()
})

describe("CanvasPersistenceController", () => {
  it("ignores recovered drafts and never saves while the project is read-only", async () => {
    vi.useFakeTimers()
    const storage = memoryStorage()
    const local = server("local-owner-draft", 0).graph
    storage.setItem(
      "boombuble:canvas-draft:shared",
      JSON.stringify({
        projectId: "shared",
        baseRevision: 4,
        graphJson: JSON.stringify(local),
        updatedAt: 1,
      }),
    )
    const save = vi.fn()
    const remote = server("authoritative", 4)
    const controller = new CanvasPersistenceController({
      adapter: { save },
      storage,
      debounceMs: 10,
      writable: false,
    })

    controller.openProject("shared", remote)
    controller.setGraph(local)
    await vi.runAllTimersAsync()

    expect(save).not.toHaveBeenCalled()
    expect(controller.getSnapshot()).toMatchObject({
      projectId: "shared",
      status: "saved",
      graph: remote.graph,
      baseRevision: 4,
    })
    expect(storage.getItem("boombuble:canvas-draft:shared")).not.toBeNull()
  })

  it("stores a project-isolated dirty snapshot immediately and debounces saving", async () => {
    vi.useFakeTimers()
    const storage = memoryStorage()
    const save = vi.fn(async (request: CanvasSaveRequest<Graph>) => ({
      graph: request.graph,
      revision: request.baseRevision + 1,
    }))
    const controller = new CanvasPersistenceController({ adapter: { save }, storage, debounceMs: 300 })
    controller.openProject("project-a", server("base", 4))

    const edited: Graph = { nodes: [{ id: "local", prompt: "exact" }], edges: [] }
    controller.setGraph(edited)

    expect(controller.getSnapshot().status).toBe("unsaved")
    const draft = JSON.parse(storage.getItem("boombuble:canvas-draft:project-a")!) as {
      graphJson: string
    }
    expect(draft.graphJson).toBe(JSON.stringify(edited))
    expect(storage.getItem("boombuble:canvas-draft:project-b")).toBeNull()
    expect(save).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(300)
    expect(save).toHaveBeenCalledTimes(1)
    expect(controller.getSnapshot().status).toBe("saved")
    expect(storage.getItem("boombuble:canvas-draft:project-a")).toBeNull()
  })

  it("serializes edits that arrive during a save", async () => {
    vi.useFakeTimers()
    const first = deferred<CanvasServerRevision<Graph>>()
    const requests: CanvasSaveRequest<Graph>[] = []
    const save = vi.fn((request: CanvasSaveRequest<Graph>) => {
      requests.push(request)
      if (requests.length === 1) return first.promise
      return Promise.resolve({ graph: request.graph, revision: 3 })
    })
    const controller = new CanvasPersistenceController({ adapter: { save }, debounceMs: 10 })
    controller.openProject("p", server("base", 1))
    controller.setGraph(server("first", 0).graph)
    await vi.advanceTimersByTimeAsync(10)
    controller.setGraph(server("second", 0).graph)

    expect(save).toHaveBeenCalledTimes(1)
    first.resolve({ graph: requests[0].graph, revision: 2 })
    await first.promise
    await vi.runAllTimersAsync()
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(2))
    expect(requests[1].baseRevision).toBe(2)
    expect(requests[1].graph.nodes[0].id).toBe("second")
    expect(controller.getSnapshot().status).toBe("saved")
  })

  it("retains byte-equivalent local data after failure and retries", async () => {
    vi.useFakeTimers()
    const storage = memoryStorage()
    const edited: Graph = { nodes: [{ id: "local", prompt: "空 格" }], edges: [] }
    const localJson = JSON.stringify(edited)
    const save = vi
      .fn<(request: CanvasSaveRequest<Graph>) => Promise<CanvasServerRevision<Graph>>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockImplementationOnce(async (request) => ({ graph: request.graph, revision: 9 }))
    const controller = new CanvasPersistenceController({ adapter: { save }, storage, debounceMs: 10 })
    controller.openProject("p", server("base", 8))
    controller.setGraph(edited)
    await vi.advanceTimersByTimeAsync(10)

    expect(controller.getSnapshot()).toMatchObject({ status: "failed", graphJson: localJson })
    const persisted = JSON.parse(storage.getItem("boombuble:canvas-draft:p")!) as { graphJson: string }
    expect(persisted.graphJson).toBe(localJson)

    await controller.retry()
    expect(save).toHaveBeenCalledTimes(2)
    expect(JSON.stringify(save.mock.calls[1][0].graph)).toBe(localJson)
    expect(controller.getSnapshot().status).toBe("saved")
  })

  it("preserves separate local and server graphs on a save conflict", async () => {
    vi.useFakeTimers()
    const authoritative = server("server-new", 7)
    const save = vi.fn(async () => {
      throw new CanvasPersistenceConflictError(authoritative)
    })
    const controller = new CanvasPersistenceController({ adapter: { save }, debounceMs: 10 })
    controller.openProject("p", server("base", 6))
    const local = server("local-dirty", 0).graph
    controller.setGraph(local)
    await vi.advanceTimersByTimeAsync(10)

    expect(controller.getSnapshot()).toMatchObject({
      status: "conflict",
      graph: local,
      graphJson: JSON.stringify(local),
      serverGraph: authoritative.graph,
      serverRevision: 7,
    })

    const editedAgain = server("local-newer", 0).graph
    controller.setGraph(editedAgain)
    expect(controller.getSnapshot()).toMatchObject({
      status: "conflict",
      graph: editedAgain,
      serverGraph: authoritative.graph,
      serverRevision: 7,
    })
    expect(save).toHaveBeenCalledTimes(1)
  })

  it("retries an equal-base draft on refresh and conflicts on an older base", async () => {
    vi.useFakeTimers()
    const storage = memoryStorage()
    const local = server("local", 0).graph
    storage.setItem(
      "boombuble:canvas-draft:equal",
      JSON.stringify({ projectId: "equal", baseRevision: 3, graphJson: JSON.stringify(local), updatedAt: 1 }),
    )
    storage.setItem(
      "boombuble:canvas-draft:older",
      JSON.stringify({ projectId: "older", baseRevision: 2, graphJson: JSON.stringify(local), updatedAt: 1 }),
    )
    const save = vi.fn(async (request: CanvasSaveRequest<Graph>) => ({ graph: request.graph, revision: 4 }))
    const controller = new CanvasPersistenceController({ adapter: { save }, storage, debounceMs: 20 })

    controller.openProject("equal", server("server", 3))
    expect(controller.getSnapshot().status).toBe("unsaved")
    await vi.advanceTimersByTimeAsync(20)
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ projectId: "equal", baseRevision: 3 }))

    controller.openProject("older", server("server-new", 3))
    expect(controller.getSnapshot()).toMatchObject({
      status: "conflict",
      graph: local,
      serverGraph: server("server-new", 3).graph,
    })
  })

  it("requires explicit load-server or keep-local conflict resolution", async () => {
    const storage = memoryStorage()
    const local = server("local", 0).graph
    storage.setItem(
      "boombuble:canvas-draft:p",
      JSON.stringify({ projectId: "p", baseRevision: 1, graphJson: JSON.stringify(local), updatedAt: 1 }),
    )
    const save = vi.fn(async (request: CanvasSaveRequest<Graph>) => ({ graph: request.graph, revision: 3 }))
    const controller = new CanvasPersistenceController({ adapter: { save }, storage })
    const remote = server("remote", 2)
    controller.openProject("p", remote)

    controller.loadServer()
    expect(controller.getSnapshot()).toMatchObject({ status: "saved", graph: remote.graph, baseRevision: 2 })
    expect(storage.getItem("boombuble:canvas-draft:p")).toBeNull()

    storage.setItem(
      "boombuble:canvas-draft:p",
      JSON.stringify({ projectId: "p", baseRevision: 1, graphJson: JSON.stringify(local), updatedAt: 1 }),
    )
    controller.openProject("p", remote)
    await controller.keepLocal()
    expect(save).toHaveBeenCalledWith({ projectId: "p", graph: local, baseRevision: 2 })
    expect(controller.getSnapshot()).toMatchObject({ status: "saved", graph: local, baseRevision: 3 })
  })

  it("reconciles a refreshed server head without replacing dirty local bytes", () => {
    const local = server("local-dirty", 0).graph
    const controller = new CanvasPersistenceController({
      adapter: { save: vi.fn() },
      debounceMs: 60_000,
    })
    controller.openProject("p", server("base", 4))
    controller.setGraph(local)

    controller.reconcileServer("p", server("remote", 5))

    expect(controller.getSnapshot()).toMatchObject({
      status: "conflict",
      graph: local,
      graphJson: JSON.stringify(local),
      serverGraph: server("remote", 5).graph,
      serverRevision: 5,
    })
    controller.dispose()
  })

  it("keeps a locally materialized media result when refresh returns the older graph", () => {
    const controller = new CanvasPersistenceController<Graph>({
      adapter: { save: vi.fn() },
      debounceMs: 60_000,
    })
    controller.openProject("p", server("base", 4))
    const local = {
      nodes: [
        { id: "base" },
        { id: "generated-image", prompt: "生成结果" },
      ],
      edges: [],
    }

    controller.setGraph(local)
    controller.reconcileServer("p", server("base", 4))

    expect(controller.getSnapshot()).toMatchObject({
      status: "unsaved",
      graph: local,
      graphJson: JSON.stringify(local),
      baseRevision: 4,
    })
    controller.dispose()
  })

  it("keeps a recovered graph when an equal-revision empty bootstrap arrives", () => {
    const recovered = server("recovered-image", 0).graph
    const controller = new CanvasPersistenceController<Graph>({
      adapter: { save: vi.fn() },
      isEmptyGraph: (graph) => graph.nodes.length === 0 && graph.edges.length === 0,
    })
    controller.openProject("p", { graph: recovered, revision: 1 })

    controller.reconcileServer("p", { graph: { nodes: [], edges: [] }, revision: 1 })

    expect(controller.getSnapshot()).toMatchObject({
      status: "saved",
      graph: recovered,
      baseRevision: 1,
    })
    controller.dispose()
  })

  it("accepts a higher-revision empty server graph", () => {
    const recovered = server("recovered-image", 0).graph
    const controller = new CanvasPersistenceController<Graph>({
      adapter: { save: vi.fn() },
      isEmptyGraph: (graph) => graph.nodes.length === 0 && graph.edges.length === 0,
    })
    controller.openProject("p", { graph: recovered, revision: 1 })

    controller.reconcileServer("p", { graph: { nodes: [], edges: [] }, revision: 2 })

    expect(controller.getSnapshot()).toMatchObject({
      status: "saved",
      graph: { nodes: [], edges: [] },
      baseRevision: 2,
    })
    controller.dispose()
  })

  it("can keep the displayed graph during an ambiguous empty refresh", () => {
    const recovered = server("recovered-image", 0).graph
    const controller = new CanvasPersistenceController<Graph>({
      adapter: { save: vi.fn() },
      isEmptyGraph: (graph) => graph.nodes.length === 0 && graph.edges.length === 0,
    })
    controller.openProject("p", { graph: recovered, revision: 1 })

    controller.reconcileServer(
      "p",
      { graph: { nodes: [], edges: [] }, revision: 2 },
      { preserveLocalOnEmpty: true },
    )

    expect(controller.getSnapshot()).toMatchObject({
      status: "saved",
      graph: recovered,
      baseRevision: 1,
    })
    controller.dispose()
  })

  it("ignores stale refreshes below the opened revision", () => {
    const local = server("local", 0).graph
    const controller = new CanvasPersistenceController<Graph>({
      adapter: { save: vi.fn() },
      debounceMs: 60_000,
    })
    controller.openProject("p", { graph: local, revision: 5 })

    controller.reconcileServer("p", server("stale-empty", 4))

    expect(controller.getSnapshot()).toMatchObject({
      status: "saved",
      graph: local,
      baseRevision: 5,
    })
    controller.dispose()
  })

  it("rebases a dirty draft onto a server-owned runtime revision without conflict", async () => {
    vi.useFakeTimers()
    const save = vi.fn(async (request: CanvasSaveRequest<Graph>) => ({
      graph: request.graph,
      revision: request.baseRevision + 1,
    }))
    const controller = new CanvasPersistenceController({
      adapter: { save },
      debounceMs: 10,
    })
    controller.openProject("p", server("base", 4))
    const merged = { nodes: [{ id: "local", prompt: "未保存提示词" }], edges: [] }
    controller.setGraph(merged)

    controller.rebaseLocal("p", merged, 5)

    expect(controller.getSnapshot()).toMatchObject({
      status: "unsaved",
      graph: merged,
      baseRevision: 5,
      serverGraph: null,
    })
    await vi.advanceTimersByTimeAsync(10)
    expect(save).toHaveBeenCalledWith({ projectId: "p", graph: merged, baseRevision: 5 })
    expect(controller.getSnapshot()).toMatchObject({ status: "saved", baseRevision: 6 })
  })

  it("drains a new project's edit after switching during an in-flight save", async () => {
    vi.useFakeTimers()
    const first = deferred<CanvasServerRevision<Graph>>()
    const save = vi
      .fn<(request: CanvasSaveRequest<Graph>) => Promise<CanvasServerRevision<Graph>>>()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(async (request) => ({ graph: request.graph, revision: 8 }))
    const controller = new CanvasPersistenceController({ adapter: { save }, debounceMs: 10 })
    controller.openProject("first", server("first-base", 1))
    controller.setGraph(server("first-edit", 0).graph)
    await vi.advanceTimersByTimeAsync(10)

    controller.openProject("second", server("second-base", 7))
    controller.setGraph(server("second-edit", 0).graph)
    first.resolve(server("first-edit", 2))
    await first.promise
    await vi.runAllTimersAsync()

    expect(save).toHaveBeenCalledTimes(2)
    expect(save.mock.calls[1][0]).toMatchObject({ projectId: "second", baseRevision: 7 })
    expect(controller.getSnapshot()).toMatchObject({ projectId: "second", status: "saved" })
  })
})
