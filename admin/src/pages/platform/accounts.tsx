import { Header } from "@/components/layout/header";
import { getUserAccounts, STORES } from "@/lib/mock-data";

const roleLabels = {
  platform_admin: { label: "平台管理员", color: "bg-primary/10 text-primary" },
  shop_manager: { label: "店长", color: "bg-tertiary/10 text-tertiary" },
};

export default function AccountsPage() {
  const accounts = getUserAccounts();
  const storeName = (id: string | null) => STORES.find((s) => s.id === id)?.name || "—";

  return (
    <div className="pb-8">
      <Header title="账号管理" subtitle="用户权限与角色管理" />

      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                  <th className="pb-3 pr-4">用户名</th>
                  <th className="pb-3 pr-4">邮箱</th>
                  <th className="pb-3 pr-4">角色</th>
                  <th className="pb-3 pr-4">所属门店</th>
                  <th className="pb-3 pr-4">最后登录</th>
                  <th className="pb-3">状态</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((a) => {
                  const r = roleLabels[a.role];
                  return (
                    <tr key={a.id} className="border-b border-outline-variant/5">
                      <td className="py-4 pr-4">
                        <div className="flex items-center gap-3">
                          <div className="flex h-8 w-8 items-center justify-center rounded-full primary-gradient text-xs font-bold text-white">
                            {a.name[0]}
                          </div>
                          <span className="font-bold text-on-surface">{a.name}</span>
                        </div>
                      </td>
                      <td className="py-4 pr-4 text-on-surface-variant">{a.email}</td>
                      <td className="py-4 pr-4">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${r.color}`}>{r.label}</span>
                      </td>
                      <td className="py-4 pr-4 text-on-surface-variant">{storeName(a.storeId)}</td>
                      <td className="py-4 pr-4 text-xs text-on-surface-variant">{a.lastLogin}</td>
                      <td className="py-4">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          a.status === "active" ? "bg-success/10 text-success" : "bg-on-surface-variant/10 text-on-surface-variant"
                        }`}>
                          {a.status === "active" ? "正常" : "停用"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
