"use client";

import { useState, useEffect } from "react";

export function Nav() {
  const [activeSection, setActiveSection] = useState("");

  useEffect(() => {
    const sections = ["features", "roi", "testimonials", "pricing", "faq"];

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setActiveSection(entry.target.id);
          }
        });
      },
      { rootMargin: "-40% 0% -55% 0%", threshold: 0 }
    );

    sections.forEach((id) => {
      const element = document.getElementById(id);
      if (element) observer.observe(element);
    });

    return () => observer.disconnect();
  }, []);

  const navItems = [
    { id: "features", label: "功能" },
    { id: "roi", label: "投资回报" },
    { id: "testimonials", label: "客户见证" },
    { id: "pricing", label: "定价" },
    { id: "faq", label: "常见问题" },
  ];

  return (
    <nav className="sticky top-0 z-50 nav-blur">
      <div className="max-w-page mx-auto px-6 py-4 flex items-center justify-between h-16">
        <a href="#" className="flex items-center gap-3 hover:opacity-80 transition-opacity">
          <div className="logo-mark">M</div>
          <div className="font-bold text-lg">MOII 店长版</div>
        </a>
        <div className="hidden sm:flex items-center gap-8">
          {navItems.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              className={`nav-link transition-colors ${
                activeSection === item.id ? "active text-white" : "text-white/70"
              }`}
            >
              {item.label}
            </a>
          ))}
        </div>
        <a href="#trial" className="btn-primary btn-sm hidden sm:inline-flex">
          申请试用 <span>→</span>
        </a>
      </div>
    </nav>
  );
}
