import Link from "next/link";

const footerLinks = [
  { href: "/", label: "产品" },
  { href: "/about", label: "关于" },
  { href: "mailto:hi@moii.app", label: "联系" },
];

export function Footer() {
  return (
    <footer className="mt-24 border-t border-[rgb(var(--border))]">
      <div className="mx-auto flex max-w-page flex-col gap-4 px-4 py-8 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <p className="text-sm text-[rgb(var(--text))]/70">
          © {new Date().getFullYear()} MOII · 你的网吧 AI 小伙伴
        </p>
        <ul className="flex items-center gap-6">
          {footerLinks.map((link) => (
            <li key={link.href}>
              <Link
                href={link.href}
                className="text-sm text-[rgb(var(--text))]/70 transition-colors hover:text-primary"
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </footer>
  );
}
