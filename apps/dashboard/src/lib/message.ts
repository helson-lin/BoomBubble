export type MessageType = "success" | "error" | "info" | "warning"

export type MessageItem = {
  id: number
  type: MessageType
  content: string
}

let sequence = 0
let items: MessageItem[] = []
const listeners = new Set<() => void>()

function emit() {
  listeners.forEach((listener) => listener())
}

export function subscribeMessages(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function getMessages() {
  return items
}

export function closeMessage(id: number) {
  items = items.filter((item) => item.id !== id)
  emit()
}

function open(type: MessageType, content: string, duration = 3600) {
  const id = ++sequence
  items = [...items.slice(-3), { id, type, content }]
  emit()
  if (duration > 0) window.setTimeout(() => closeMessage(id), duration)
  return () => closeMessage(id)
}

export const message = {
  success: (content: string, duration?: number) => open("success", content, duration),
  error: (content: string, duration = 5200) => open("error", content, duration),
  info: (content: string, duration?: number) => open("info", content, duration),
  warning: (content: string, duration = 4400) => open("warning", content, duration),
}
