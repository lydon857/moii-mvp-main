export function TopNotice() {
  return (
    <div className="top-notice relative z-20">
      <div className="max-w-page mx-auto px-6 py-2.5 flex items-center justify-center gap-3 text-center">
        <span className="mono text-[11px] text-[#7AABFF]">[alpha]</span>
        <span className="text-mute">
          MOII 内测中 · 3 家试点电竞馆 5/31 同步上线
        </span>
        <a
          href="#cta"
          className="text-[#7AABFF] hover:underline flex items-center gap-1"
        >
          了解详情 <span>→</span>
        </a>
      </div>
    </div>
  );
}
