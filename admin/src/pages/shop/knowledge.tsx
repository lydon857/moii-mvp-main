import { Header } from "@/components/layout/header";
import { getKnowledgeItems } from "@/lib/mock-data";

const categoryLabels: Record<string, { label: string; icon: string; color: string }> = {
  game: { label: "游戏推荐", icon: "sports_esports", color: "text-tertiary bg-tertiary/10" },
  faq: { label: "场馆FAQ", icon: "help", color: "text-chart-5 bg-chart-5/10" },
};

export default function KnowledgePage() {
  const items = getKnowledgeItems();
  const gameItems = items.filter((i) => i.category === "game");
  const faqItems = items.filter((i) => i.category === "faq");

  return (
    <div className="pb-8">
      <Header title="知识库" subtitle="观音桥店 · Dify RAG 知识库管理" />

      {/* Stats */}
      <div className="flex gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">知识库总数</span>
          <p className="text-lg font-black text-on-surface">{items.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">总条目</span>
          <p className="text-lg font-black text-on-surface">{items.reduce((s, i) => s + i.itemCount, 0)}</p>
        </div>
      </div>

      {/* Game Section */}
      <div className="px-8 mb-8">
        <h2 className="mb-4 flex items-center gap-2 text-sm font-bold text-on-surface">
          <span className="material-symbols-outlined text-tertiary text-[20px]">sports_esports</span>
          游戏推荐库
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {gameItems.map((item) => (
            <div key={item.id} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-5 transition-all hover:bg-surface-high/60">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-sm font-bold text-on-surface">{item.title}</h3>
                  <p className="mt-1 text-xs text-on-surface-variant">{item.itemCount} 条游戏数据</p>
                </div>
                <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${categoryLabels[item.category].color}`}>
                  {categoryLabels[item.category].label}
                </span>
              </div>
              <div className="mt-4 flex items-center justify-between">
                <span className="text-[10px] text-on-surface-variant/60">更新于 {item.updatedAt}</span>
                <button className="flex items-center gap-1 text-[10px] font-bold text-primary hover:text-primary/80 transition-colors">
                  <span className="material-symbols-outlined text-[14px]">edit</span>
                  编辑
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* FAQ Section */}
      <div className="px-8">
        <h2 className="mb-4 flex items-center gap-2 text-sm font-bold text-on-surface">
          <span className="material-symbols-outlined text-chart-5 text-[20px]">help</span>
          场馆 FAQ 库
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {faqItems.map((item) => (
            <div key={item.id} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-5 transition-all hover:bg-surface-high/60">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-sm font-bold text-on-surface">{item.title}</h3>
                  <p className="mt-1 text-xs text-on-surface-variant">{item.itemCount} 条 FAQ</p>
                </div>
                <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${categoryLabels[item.category].color}`}>
                  {categoryLabels[item.category].label}
                </span>
              </div>
              <div className="mt-4 flex items-center justify-between">
                <span className="text-[10px] text-on-surface-variant/60">更新于 {item.updatedAt}</span>
                <button className="flex items-center gap-1 text-[10px] font-bold text-primary hover:text-primary/80 transition-colors">
                  <span className="material-symbols-outlined text-[14px]">edit</span>
                  编辑
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
