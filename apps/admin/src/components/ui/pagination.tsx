import { ChevronLeft, ChevronRight, MoreHorizontal } from "lucide-react"
import { Button } from "./button"
import { Select } from "./select"

type PaginationProps = {
  page: number
  pageSize: number
  total: number
  onPageChange: (page: number) => void
  onPageSizeChange: (pageSize: number) => void
  disabled?: boolean
}

function pageItems(page: number, totalPages: number): Array<number | "ellipsis"> {
  if (totalPages <= 7) return Array.from({ length: totalPages }, (_, index) => index + 1)
  if (page <= 4) return [1, 2, 3, 4, 5, "ellipsis", totalPages]
  if (page >= totalPages - 3) return [1, "ellipsis", totalPages - 4, totalPages - 3, totalPages - 2, totalPages - 1, totalPages]
  return [1, "ellipsis", page - 1, page, page + 1, "ellipsis", totalPages]
}

export function Pagination({ page, pageSize, total, onPageChange, onPageSizeChange, disabled = false }: PaginationProps) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)
  return <div className="ui-pagination"><div className="ui-pagination-summary"><span>共 {total} 条</span><span>{start}–{end}</span></div><nav className="ui-pagination-nav" aria-label="列表分页"><Button type="button" variant="outline" size="icon" aria-label="上一页" disabled={disabled || page <= 1} onClick={() => onPageChange(page - 1)}><ChevronLeft size={15} /></Button><div className="ui-pagination-pages">{pageItems(page, totalPages).map((item, index) => item === "ellipsis" ? <span key={`ellipsis-${index}`} className="ui-pagination-ellipsis" aria-hidden><MoreHorizontal size={15} /></span> : <Button key={item} type="button" variant={item === page ? "default" : "ghost"} size="icon" aria-label={`第 ${item} 页`} aria-current={item === page ? "page" : undefined} disabled={disabled} onClick={() => onPageChange(item)}>{item}</Button>)}</div><Button type="button" variant="outline" size="icon" aria-label="下一页" disabled={disabled || page >= totalPages} onClick={() => onPageChange(page + 1)}><ChevronRight size={15} /></Button></nav><label className="ui-pagination-size"><span>每页</span><Select value={pageSize} disabled={disabled} onChange={(event) => onPageSizeChange(Number(event.target.value))} aria-label="每页条数"><option value={10}>10</option><option value={20}>20</option><option value={50}>50</option></Select><span>条</span></label></div>
}
