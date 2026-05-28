"use client";

import { useState } from "react";
import { FAQ as FAQ_DATA } from "@/lib/constants";

export function FAQ() {
  const [openIdx, setOpenIdx] = useState<number | null>(null);

  return (
    <section className="relative z-10 py-24 bg-gradient-to-b from-transparent via-blue/[0.05] to-transparent">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-16">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            常见问题
          </h2>
        </div>

        <div className="max-w-2xl mx-auto space-y-3">
          {FAQ_DATA.map((item, idx) => (
            <div key={idx} className="card p-6">
              <button
                onClick={() => setOpenIdx(openIdx === idx ? null : idx)}
                className="w-full flex items-center justify-between text-left"
              >
                <h3 className="font-bold text-lg">{item.q}</h3>
                <span
                  className={`text-2xl transition-transform duration-300 ${
                    openIdx === idx ? "rotate-180" : ""
                  }`}
                >
                  ▼
                </span>
              </button>

              {openIdx === idx && (
                <p className="mt-4 text-dim leading-relaxed border-t border-white/[0.08] pt-4">
                  {item.a}
                </p>
              )}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
