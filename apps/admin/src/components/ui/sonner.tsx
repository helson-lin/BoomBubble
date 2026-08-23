import { Toaster as Sonner } from "sonner"

export function Toaster() {
  return <Sonner position="bottom-right" closeButton richColors toastOptions={{ classNames: { toast: "ui-sonner-toast", title: "ui-sonner-title", description: "ui-sonner-description" } }} />
}
