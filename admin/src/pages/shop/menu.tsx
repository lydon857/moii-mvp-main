import { useState } from "react";
import { Header } from "@/components/layout/header";
import { getMenuItems } from "@/lib/mock-data";
import type { MenuItem } from "@/types";

type CategoryFilter = "all" | "饮料" | "食品" | "零食";

const categories: { label: string; value: CategoryFilter }[] = [
  { label: "全部", value: "all" },
  { label: "饮料", value: "饮料" },
  { label: "食品", value: "食品" },
  { label: "零食", value: "零食" },
];

export default function MenuPage() {
  const [items, setItems] = useState<MenuItem[]>(getMenuItems);
  const [filter, setFilter] = useState<CategoryFilter>("all");

  const filtered = filter === "all" ? items : items.filter((i) => i.category === filter);

  const toggleAvailable = (id: string) => {
    setItems((prev) => prev.map((i) => (i.id === id ? { ...i, available: !i.available } : i)));
  };

  return (
    <div className="pb-8">
      <Header title="菜单管理" subtitle="观音桥店 · 商品管理" />

      {/* Stats */}
      <div className="flex gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">总商品</span>
          <p className="text-lg font-black text-on-surface">{items.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">上架中</span>
          <p className="text-lg font-black text-success">{items.filter((i) => i.available).length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">已下架</span>
          <p className="text-lg font-black text-destructive">{items.filter((i) => !i.available).length}</p>
        </div>
      </div>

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
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                  <th className="pb-3 pr-4">商品名称</th>
                  <th className="pb-3 pr-4">分类</th>
                  <th className="pb-3 pr-4">价格</th>
                  <th className="pb-3 pr-4">热销</th>
                  <th className="pb-3 pr-4">状态</th>
                  <th className="pb-3">操作</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((item) => (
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
                      {item.isHot && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-bold text-destructive">
                          <span className="material-symbols-outlined text-[12px]">local_fire_department</span>
                          热销
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4">
                      <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        item.available ? "bg-success/10 text-success" : "bg-on-surface-variant/10 text-on-surface-variant"
                      }`}>
                        {item.available ? "上架" : "下架"}
                      </span>
                    </td>
                    <td className="py-3">
                      <button
                        onClick={() => toggleAvailable(item.id)}
                        className={`rounded-lg px-3 py-1 text-[10px] font-bold transition-all ${
                          item.available
                            ? "bg-destructive/10 text-destructive hover:bg-destructive/20"
                            : "bg-success/10 text-success hover:bg-success/20"
                        }`}
                      >
                        {item.available ? "下架" : "上架"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
