import { cn } from "../../lib/utils"

export function Switch({ checked, onCheckedChange, disabled = false }: { checked: boolean; onCheckedChange: (checked: boolean) => void; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={checked} disabled={disabled} onClick={() => onCheckedChange(!checked)} className={cn("ui-switch", checked && "ui-switch-checked")}><span /></button>
}
