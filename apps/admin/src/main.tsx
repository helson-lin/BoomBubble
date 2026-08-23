import React from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { Refine } from "@refinedev/core"
import routerProvider from "@refinedev/react-router"
import { App as AntdApp, ConfigProvider, theme } from "antd"
import { dataProvider } from "./providers"
import { AdminApp } from "./app"
import "antd/dist/reset.css"
import "./styles.css"

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ConfigProvider
        theme={{
          algorithm: theme.defaultAlgorithm,
          token: {
            colorPrimary: "#a9874d",
            colorInfo: "#a9874d",
            colorSuccess: "#347d65",
            colorWarning: "#b87527",
            colorError: "#bd4f4f",
            colorBgLayout: "#f4f6f5",
            colorBgContainer: "#ffffff",
            colorText: "#1f2933",
            colorTextSecondary: "#68747c",
            colorBorderSecondary: "#e2e7e5",
            borderRadius: 8,
            borderRadiusLG: 12,
            controlHeight: 36,
          },
          components: {
            Layout: { headerBg: "#ffffff", bodyBg: "#f4f6f5", siderBg: "#182521" },
            Menu: { darkItemBg: "#182521", darkItemSelectedBg: "#b89b63", darkItemSelectedColor: "#182521", darkItemHoverBg: "#24352e" },
            Card: { headerFontSize: 15, headerHeight: 54 },
            Table: { headerBg: "#f7f8f7", headerColor: "#45535a", rowHoverBg: "#fbfaf6" },
          },
        }}
      >
        <AntdApp>
          <Refine dataProvider={dataProvider} routerProvider={routerProvider} resources={[]}>
            <AdminApp />
          </Refine>
        </AntdApp>
      </ConfigProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
