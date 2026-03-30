import { Outlet } from "react-router-dom";
import { Sidebar, type NavItem } from "./sidebar";

const platformNavItems: NavItem[] = [
  { label: "全局概览", href: "/overview", icon: "space_dashboard" },
  { label: "门店管理", href: "/stores", icon: "storefront" },
  { label: "账号管理", href: "/accounts", icon: "group" },
  { label: "模型监控", href: "/monitoring", icon: "monitor_heart" },
  { label: "数据分析", href: "/analytics", icon: "analytics" },
  { label: "系统配置", href: "/system", icon: "tune" },
  { label: "日志中心", href: "/logs", icon: "description" },
];

export function PlatformLayout() {
  return (
    <div className="flex min-h-screen">
      <Sidebar items={platformNavItems} title="平台管理" />
      <main className="ml-60 flex-1">
        <Outlet />
      </main>
    </div>
  );
}
