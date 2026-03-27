import { Link, useLocation } from "react-router-dom";

export interface NavItem {
  label: string;
  href: string;
  icon: string;
}

interface SidebarProps {
  items: NavItem[];
  title?: string;
}

export function Sidebar({ items, title = "店长后台" }: SidebarProps) {
  const { pathname } = useLocation();

  return (
    <aside className="fixed left-0 top-0 z-40 flex h-full w-60 flex-col bg-surface-low">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <img src="/logo.png" alt="8pclaw" className="h-8 w-8 object-contain" />
        <div>
          <div className="text-sm font-black tracking-tight text-primary">8pclaw</div>
          <div className="text-[10px] text-on-surface-variant">{title}</div>
        </div>
      </div>

      <nav className="mt-2 flex-1 space-y-1 px-3">
        {items.map((item) => {
          const isActive = pathname === item.href;
          return (
            <Link
              key={item.href}
              to={item.href}
              className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                isActive
                  ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                  : "text-on-surface-variant hover:bg-surface-mid hover:text-on-surface"
              }`}
            >
              <span
                className="material-symbols-outlined text-[20px]"
                style={{
                  fontVariationSettings: isActive
                    ? "'FILL' 1, 'wght' 400"
                    : "'FILL' 0, 'wght' 400",
                }}
              >
                {item.icon}
              </span>
              {item.label}
            </Link>
          );
        })}
      </nav>

      <div className="px-5 py-4 text-[10px] text-on-surface-variant/40">
        8pclaw AI v1.0
      </div>
    </aside>
  );
}
