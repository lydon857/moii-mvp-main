interface HeaderProps {
  title: string;
  subtitle?: string;
}

export function Header({ title, subtitle }: HeaderProps) {
  return (
    <header className="flex items-center justify-between px-8 py-5">
      <div>
        <h1 className="text-2xl font-black tracking-tight">{title}</h1>
        {subtitle && (
          <p className="mt-0.5 text-sm text-on-surface-variant">{subtitle}</p>
        )}
      </div>
      <div className="flex items-center gap-4">
        <div className="glass flex items-center gap-2 rounded-lg bg-surface-mid/60 px-3 py-2 text-xs text-on-surface-variant">
          <span className="material-symbols-outlined text-[16px]">storefront</span>
          观音桥店
        </div>
        <div className="flex h-8 w-8 items-center justify-center rounded-full primary-gradient text-xs font-bold text-white">
          肖
        </div>
      </div>
    </header>
  );
}
