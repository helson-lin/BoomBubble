import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react"
import { cn } from "../../lib/utils"

export function Table({ className, ...props }: HTMLAttributes<HTMLTableElement>) { return <div className="ui-table-wrap"><table className={cn("ui-table", className)} {...props} /></div> }
export function TableHeader(props: HTMLAttributes<HTMLTableSectionElement>) { return <thead className="ui-table-header" {...props} /> }
export function TableBody(props: HTMLAttributes<HTMLTableSectionElement>) { return <tbody {...props} /> }
export function TableRow({ className, ...props }: HTMLAttributes<HTMLTableRowElement>) { return <tr className={cn("ui-table-row", className)} {...props} /> }
export function TableHead({ className, ...props }: ThHTMLAttributes<HTMLTableCellElement>) { return <th className={cn("ui-table-head", className)} {...props} /> }
export function TableCell({ className, ...props }: TdHTMLAttributes<HTMLTableCellElement>) { return <td className={cn("ui-table-cell", className)} {...props} /> }
export function EmptyTable({ children = "暂无数据" }: { children?: ReactNode }) { return <div className="ui-empty-table">{children}</div> }
