type BreadcrumbItem = {
  label: string;
  href?: string;
};

interface BreadcrumbProps {
  items: BreadcrumbItem[];
}

export default function Breadcrumb({ items }: BreadcrumbProps) {
  return (
    <nav
      aria-label="breadcrumb"
      className="flex items-center gap-1.5 text-sm text-dim mb-8"
    >
      <a href="/" className="text-mute hover:text-white transition-colors">
        首页
      </a>
      {items.map((item, index) => (
        <div key={index} className="flex items-center gap-1.5">
          <span className="text-faint">/</span>
          {item.href ? (
            <a
              href={item.href}
              className="text-mute hover:text-white transition-colors"
            >
              {item.label}
            </a>
          ) : (
            <span className="text-white">{item.label}</span>
          )}
        </div>
      ))}
    </nav>
  );
}
