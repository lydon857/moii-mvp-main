import { Outlet } from "react-router-dom";
import { Sidebar, type NavItem } from "./sidebar";
import { AiChatPanel } from "../chat/ai-chat-panel";

const shopNavItems: NavItem[] = [
  { label: "仪表盘", href: "/dashboard", icon: "dashboard" },
  { label: "对话日志", href: "/conversations", icon: "chat" },
  { label: "设备管理", href: "/devices", icon: "computer" },
  { label: "菜单管理", href: "/menu", icon: "restaurant" },
  { label: "知识库", href: "/knowledge", icon: "menu_book" },
  { label: "操作指南", href: "/guide", icon: "help_center" },
  { label: "设置", href: "/settings", icon: "settings" },
];

export function ShopLayout() {
  return (
    <div className="flex min-h-screen">
      <Sidebar items={shopNavItems} title="店长后台" />
      <main className="ml-60 flex-1">
        <Outlet />
      </main>
      <AiChatPanel />
    </div>
  );
}
