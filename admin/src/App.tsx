import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { ShopLayout } from "@/components/layout/shop-layout";
import { PlatformLayout } from "@/components/layout/platform-layout";
import ShopDashboard from "@/pages/shop/dashboard";
import PlatformOverview from "@/pages/platform/overview";

function ComingSoon({ title }: { title: string }) {
  return (
    <div className="flex h-[60vh] items-center justify-center">
      <div className="text-center">
        <span className="material-symbols-outlined text-5xl text-on-surface-variant/30">construction</span>
        <p className="mt-4 text-lg font-bold text-on-surface-variant/60">{title}</p>
        <p className="mt-1 text-sm text-on-surface-variant/40">开发中，敬请期待</p>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Redirect root to shop dashboard */}
        <Route path="/" element={<Navigate to="/dashboard" replace />} />

        {/* Shop Manager Routes */}
        <Route element={<ShopLayout />}>
          <Route path="/dashboard" element={<ShopDashboard />} />
          <Route path="/conversations" element={<ComingSoon title="对话日志" />} />
          <Route path="/devices" element={<ComingSoon title="设备管理" />} />
          <Route path="/menu" element={<ComingSoon title="菜单管理" />} />
          <Route path="/knowledge" element={<ComingSoon title="知识库" />} />
          <Route path="/settings" element={<ComingSoon title="设置" />} />
        </Route>

        {/* Platform Admin Routes */}
        <Route element={<PlatformLayout />}>
          <Route path="/overview" element={<PlatformOverview />} />
          <Route path="/stores" element={<ComingSoon title="门店管理" />} />
          <Route path="/accounts" element={<ComingSoon title="账号管理" />} />
          <Route path="/monitoring" element={<ComingSoon title="模型监控" />} />
          <Route path="/analytics" element={<ComingSoon title="数据分析" />} />
          <Route path="/system" element={<ComingSoon title="系统配置" />} />
          <Route path="/logs" element={<ComingSoon title="日志中心" />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
