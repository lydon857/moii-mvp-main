import { useState } from "react";
import { Header } from "@/components/layout/header";
import { useApi } from "@/hooks/use-api";
import { getMenuList } from "@/lib/api";

type CategoryFilter = "all" | "饮料" | "食品" | "零食";

const categories: { label: string; value: CategoryFilter }[] = [
  { label: "全部", value: "all" },
  { label: "饮料", value: "饮料" },
  { label: "食品", value: "食品" },
  { label: "零食", value: "零食" },
];

export default function MenuPage() {
  const [filter, setFilter] = useState<CategoryFilter>("all");

  const menuData = useApi(() => getMenuList(filter === "all" ? "all" : filter), [filter]);
  const allData = useApi(() => getMenuList("all"));

  const items = menuData.data?.products ?? [];
  const allItems = allData.data?.products ?? [];

  return (
    <div className="pb-8">
      <Header title="菜单管理" subtitle="观音桥店 · 商品管理" />

      {/* Stats */}
      <div className="flex gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">总商品</span>
          <p className="text-lg font-black text-on-surface">{allData.loading ? "..." : allItems.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">热销商品</span>
          <p className="text-lg font-black text-success">{allData.loading ? "..." : allItems.filter((i) => i.hot).length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">分类数</span>
          <p className="text-lg font-black text-secondary">{allData.loading ? "..." : new Set(allItems.map((i) => i.category)).size}</p>
        </div>
      </div>

      {menuData.error && (
        <div className="mx-8 mb-4 rounded-lg bg-destructive/10 px-4 py-2 text-xs text-destructive">
          菜单加载失败: {menuData.error}
        </div>
      )}

      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          {/* Category Tabs */}
          <div className="mb-5 flex items-center gap-2">
            {categories.map((c) => (
              <button
                key={c.value}
                onClick={() => setFilter(c.value)}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                  filter === c.value
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "bg-surface-low text-on-surface-variant hover:bg-surface-high"
                }`}
              >
                {c.label}
              </button>
            ))}
          </div>

          {/* Table */}
          {menuData.loading ? (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">加载中...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                    <th className="pb-3 pr-4">商品名称</th>
                    <th className="pb-3 pr-4">分类</th>
                    <th className="pb-3 pr-4">价格</th>
                    <th className="pb-3 pr-4">热销</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.id} className="border-b border-outline-variant/5">
                      <td className="py-3 pr-4">
                        <span className="font-bold text-on-surface">{item.name}</span>
                      </td>
                      <td className="py-3 pr-4">
                        <span className="rounded-full bg-surface-low px-2 py-0.5 text-[10px] font-medium text-on-surface-variant">
                          {item.category}
                        </span>
                      </td>
                      <td className="py-3 pr-4 font-mono font-bold text-on-surface">¥{item.price}</td>
                      <td className="py-3 pr-4">
                        {item.hot && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-bold text-destructive">
                            <span className="material-symbols-outlined text-[12px]">local_fire_department</span>
                            热销
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
