import { useEffect, useState } from "react"
import { adminApi, type Role } from "../api/client"
import { Badge } from "../components/ui/badge"
import { Card, CardContent } from "../components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table"

export function RolesPage() { const [items, setItems] = useState<Role[]>([]); useEffect(() => { void adminApi.roles().then(setItems) }, []); return <section className="page-section"><div className="page-heading"><div><h1>角色管理</h1><p>当前采用受控角色目录，角色分配在用户管理中完成。</p></div></div><Card className="content-card"><CardContent className="table-content"><Table><TableHeader><TableRow><TableHead>角色</TableHead><TableHead>标识</TableHead><TableHead>说明</TableHead><TableHead>用户数</TableHead></TableRow></TableHeader><TableBody>{items.map((row) => <TableRow key={row.name}><TableCell><Badge variant={row.name === "admin" ? "warning" : "secondary"}>{row.label}</Badge></TableCell><TableCell className="font-mono">{row.name}</TableCell><TableCell>{row.description}</TableCell><TableCell>{row.user_count}</TableCell></TableRow>)}</TableBody></Table></CardContent></Card></section> }
