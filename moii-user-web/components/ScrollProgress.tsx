"use client";

import { useEffect, useState } from "react";

/**
 * 顶部滚动进度条 — 1.5px 高，随页面滚动从左到右填充。
 * 渐变跟 magic-text 一致：blue → violet → cyan。
 */
export function ScrollProgress() {
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    function update() {
      const doc = document.documentElement;
      const scrollTop = doc.scrollTop || document.body.scrollTop;
      const scrollHeight = doc.scrollHeight - doc.clientHeight;
      const p = scrollHeight > 0 ? (scrollTop / scrollHeight) * 100 : 0;
      setProgress(p);
    }
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  return (
    <div
      aria-hidden="true"
      style={{
        position: "fixed",
        top: 0,
        left: 0,
        right: 0,
        height: "1.5px",
        zIndex: 100,
        background: "transparent",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          width: `${progress}%`,
          height: "100%",
          background:
            "linear-gradient(90deg, #4D8BFF 0%, #8B5CF6 50%, #00E5FF 100%)",
          boxShadow:
            "0 0 8px rgba(77, 139, 255, 0.6), 0 0 16px rgba(139, 92, 246, 0.3)",
          transition: "width 0.1s linear",
        }}
      />
    </div>
  );
}
