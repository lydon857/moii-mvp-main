import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { ShopLayout } from "@/components/layout/shop-layout";
import { PlatformLayout } from "@/components/layout/platform-layout";

import LoginPage from "@/pages/login";
import ShopDashboard from "@/pages/shop/dashboard";
import DevicesPage from "@/pages/shop/devices";
import MenuPage from "@/pages/shop/menu";
import ConversationsPage from "@/pages/shop/conversations";
import KnowledgePage from "@/pages/shop/knowledge";
import SettingsPage from "@/pages/shop/settings";
import GuidePage from "@/pages/shop/guide";
import PlatformOverview from "@/pages/platform/overview";
import StoresPage from "@/pages/platform/stores";
import AccountsPage from "@/pages/platform/accounts";
import MonitoringPage from "@/pages/platform/monitoring";
import AnalyticsPage from "@/pages/platform/analytics";
import SystemPage from "@/pages/platform/system";
import LogsPage from "@/pages/platform/logs";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="/login" element={<LoginPage />} />

        {/* Shop Manager Routes */}
        <Route element={<ShopLayout />}>
          <Route path="/dashboard" element={<ShopDashboard />} />
          <Route path="/conversations" element={<ConversationsPage />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/menu" element={<MenuPage />} />
          <Route path="/knowledge" element={<KnowledgePage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/guide" element={<GuidePage />} />
        </Route>

        {/* Platform Admin Routes */}
        <Route element={<PlatformLayout />}>
          <Route path="/overview" element={<PlatformOverview />} />
          <Route path="/stores" element={<StoresPage />} />
          <Route path="/accounts" element={<AccountsPage />} />
          <Route path="/monitoring" element={<MonitoringPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/system" element={<SystemPage />} />
          <Route path="/logs" element={<LogsPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
