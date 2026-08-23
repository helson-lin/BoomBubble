import { useEffect, useState } from "react"
import { Card, Table, Tag, Typography } from "antd"
import { adminApi, type Role } from "../api/client"

export function RolesPage() { const [items, setItems] = useState<Role[]>([]); useEffect(() => { void adminApi.roles().then(setItems) }, []); return <section className="page-section"><Typography.Title level={2}>角色管理</Typography.Title><Typography.Text type="secondary">当前采用受控角色目录，角色分配在用户管理中完成。</Typography.Text><Card className="content-card"><Table rowKey="name" dataSource={items} columns={[{ title: "角色", dataIndex: "label", render: (value, row) => <Tag color={row.name === "admin" ? "gold" : "blue"}>{value}</Tag> }, { title: "标识", dataIndex: "name" }, { title: "说明", dataIndex: "description" }, { title: "用户数", dataIndex: "user_count" }]} /></Card></section> }
