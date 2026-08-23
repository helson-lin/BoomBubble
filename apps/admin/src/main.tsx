import React from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { Refine } from "@refinedev/core"
import routerProvider from "@refinedev/react-router"
import { App as AntdApp, ConfigProvider } from "antd"
import { dataProvider, authProvider } from "./providers"
import { AdminApp } from "./app"
import "antd/dist/reset.css"
import "./styles.css"

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ConfigProvider theme={{ token: { colorPrimary: "#a9874d", borderRadius: 8 } }}>
        <AntdApp>
          <Refine dataProvider={dataProvider} authProvider={authProvider} routerProvider={routerProvider} resources={[]}>
            <AdminApp />
          </Refine>
        </AntdApp>
      </ConfigProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
