import React from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { Refine } from "@refinedev/core"
import routerProvider from "@refinedev/react-router"
import { dataProvider } from "./providers"
import { AdminApp } from "./app"
import { Toaster } from "./components/ui/sonner"
import "./styles.css"

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Toaster />
      <Refine dataProvider={dataProvider} routerProvider={routerProvider} resources={[]}>
        <AdminApp />
      </Refine>
    </BrowserRouter>
  </React.StrictMode>,
)
