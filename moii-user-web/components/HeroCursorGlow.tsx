"use client";

import { useEffect, useRef } from "react";

/**
 * Hero 区域鼠标跟随光晕 — 在 Hero section 内移动鼠标时，跟随一个柔和发光的 blob。
 * 用 requestAnimationFrame + transform 优化，避免 setState 反复渲染。
 * 鼠标离开时光晕淡出。
 */
export function HeroCursorGlow() {
  const blobRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const blob = blobRef.current;
    if (!blob) return;
    // 寻找最近的 hero section 作为 listener 容器
    const hero = blob.parentElement?.closest("section");
    if (!hero) return;

    let frame = 0;
    let x = window.innerWidth / 2;
    let y = 300;
    let tx = x;
    let ty = y;
    let visible = false;

    function loop() {
      // 平滑跟随（lerp）— blob 慢一点追上鼠标，更"漂浮"
      x += (tx - x) * 0.12;
      y += (ty - y) * 0.12;
      blob!.style.transform = `translate3d(${x - 200}px, ${y - 200}px, 0)`;
      frame = requestAnimationFrame(loop);
    }

    function onMove(e: MouseEvent) {
      const rect = hero!.getBoundingClientRect();
      tx = e.clientX - rect.left;
      ty = e.clientY - rect.top;
      if (!visible) {
        visible = true;
        blob!.style.opacity = "0.5";
      }
    }

    function onLeave() {
      visible = false;
      blob!.style.opacity = "0";
    }

    hero.addEventListener("mousemove", onMove);
    hero.addEventListener("mouseleave", onLeave);
    frame = requestAnimationFrame(loop);

    return () => {
      cancelAnimationFrame(frame);
      hero.removeEventListener("mousemove", onMove);
      hero.removeEventListener("mouseleave", onLeave);
    };
  }, []);

  return (
    <div
      ref={blobRef}
      aria-hidden="true"
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        width: "400px",
        height: "400px",
        borderRadius: "50%",
        background:
          "radial-gradient(circle, rgba(77, 139, 255, 0.25) 0%, rgba(139, 92, 246, 0.15) 40%, transparent 70%)",
        filter: "blur(40px)",
        pointerEvents: "none",
        opacity: 0,
        transition: "opacity 0.4s ease",
        zIndex: 2,
        willChange: "transform, opacity",
      }}
    />
  );
}
