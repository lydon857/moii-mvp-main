"use client";

import { useState } from "react";
import { ROI_CALCULATOR } from "@/lib/constants";

export function RoiCalculator() {
  const [seats, setSeats] = useState(50);

  // 计算 ROI
  const calculateROI = () => {
    const dailyRevenue = seats * 150; // 假设每座每天营收 150 元
    const monthlyRevenue = dailyRevenue * 30;

    // 成本节省：人力成本
    const laborSavings = ROI_CALCULATOR.params.laborCostPerMonth;

    // 时间节省价值
    const timeSavingsValue =
      ROI_CALCULATOR.params.monthlyHoursSaved *
      ROI_CALCULATOR.params.hourlyRate;

    // 收入增长
    const revenueGrowth = monthlyRevenue * ROI_CALCULATOR.params.revenueGrowthRate;

    // 总月度节省
    const totalMonthly = laborSavings + timeSavingsValue + revenueGrowth;

    // 年度节省
    const annualSavings = totalMonthly * 12;

    return {
      dailyRevenue: dailyRevenue.toFixed(0),
      monthlyRevenue: monthlyRevenue.toFixed(0),
      laborSavings: laborSavings.toFixed(0),
      timeSavingsValue: timeSavingsValue.toFixed(0),
      revenueGrowth: revenueGrowth.toFixed(0),
      totalMonthly: totalMonthly.toFixed(0),
      annualSavings: annualSavings.toFixed(0),
    };
  };

  const roi = calculateROI();

  return (
    <section id="roi" className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-16">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            投资回报率
          </h2>
          <p className="text-[18px] text-mute max-w-[640px] mx-auto">
            {ROI_CALCULATOR.description}
          </p>
        </div>

        <div className="grid lg:grid-cols-2 gap-8">
          {/* 左侧：输入和预设 */}
          <div className="card p-8">
            <h3 className="font-bold text-lg mb-6">选择网吧规模</h3>

            {/* 预设方案 */}
            <div className="space-y-2 mb-8">
              {ROI_CALCULATOR.presets.map((preset) => (
                <button
                  key={preset.seats}
                  onClick={() => setSeats(preset.seats)}
                  className={`w-full text-left px-4 py-3 rounded-lg transition-all ${
                    seats === preset.seats
                      ? "bg-blue-500/20 border border-blue-400 text-blue-300"
                      : "bg-white/[0.04] border border-white/[0.08] text-white/80 hover:bg-white/[0.08]"
                  }`}
                >
                  <div className="font-semibold">{preset.label}</div>
                  <div className="text-xs text-white/60">
                    日均营收 ¥{preset.dailyRevenue.toLocaleString()}
                  </div>
                </button>
              ))}
            </div>

            {/* 自定义滑块 */}
            <div className="mt-8 pt-8 border-t border-white/[0.08]">
              <label className="block text-sm font-semibold mb-4">
                或自定义座位数
              </label>
              <div className="flex items-center gap-4">
                <input
                  type="range"
                  min="10"
                  max="200"
                  step="10"
                  value={seats}
                  onChange={(e) => setSeats(Number(e.target.value))}
                  className="flex-1 h-2 bg-white/[0.1] rounded-lg appearance-none cursor-pointer accent-blue-500"
                />
                <div className="w-16 text-right">
                  <span className="text-xl font-bold text-cyan-400">
                    {seats}
                  </span>
                  <span className="text-xs text-white/60 block">座</span>
                </div>
              </div>
            </div>
          </div>

          {/* 右侧：结果展示 */}
          <div className="space-y-4">
            {/* 主结果卡 */}
            <div className="card p-8 bg-gradient-to-br from-blue-500/10 via-violet-500/10 to-cyan-500/10 border border-blue-500/30">
              <div className="text-sm text-white/60 mb-2">年度节省</div>
              <div className="text-5xl font-bold text-transparent bg-gradient-to-r from-blue-400 via-violet-400 to-cyan-400 bg-clip-text mb-1">
                ¥{parseInt(roi.annualSavings).toLocaleString()}
              </div>
              <div className="text-xs text-white/60">
                相当于增加一名店长年薪
              </div>
            </div>

            {/* 详细数据 */}
            <div className="grid grid-cols-2 gap-4">
              <div className="card p-6">
                <div className="text-xs text-white/60 mb-2">人力成本节省</div>
                <div className="text-2xl font-bold text-violet-400 font-mono">
                  ¥{parseInt(roi.laborSavings).toLocaleString()}/月
                </div>
              </div>

              <div className="card p-6">
                <div className="text-xs text-white/60 mb-2">时间价值节省</div>
                <div className="text-2xl font-bold text-cyan-400 font-mono">
                  ¥{parseInt(roi.timeSavingsValue).toLocaleString()}/月
                </div>
              </div>

              <div className="card p-6">
                <div className="text-xs text-white/60 mb-2">收入增长</div>
                <div className="text-2xl font-bold text-gold-400 font-mono">
                  +¥{parseInt(roi.revenueGrowth).toLocaleString()}/月
                </div>
              </div>

              <div className="card p-6">
                <div className="text-xs text-white/60 mb-2">月度总节省</div>
                <div className="text-2xl font-bold text-blue-400 font-mono">
                  ¥{parseInt(roi.totalMonthly).toLocaleString()}/月
                </div>
              </div>
            </div>

            {/* 投资小计 */}
            <div className="card p-6 bg-white/[0.02]">
              <div className="text-xs text-white/60 mb-2">月度投资</div>
              <div className="text-3xl font-bold text-white">
                ¥{seats <= 50 ? "999" : seats <= 100 ? "1,999" : "定制"}
              </div>
              <div className="text-xs text-green-400 mt-2 font-semibold">
                ✓ 回本周期：{Math.ceil(
                  parseInt(roi.totalMonthly) > 0
                    ? (seats <= 50
                        ? 999
                        : seats <= 100
                          ? 1999
                          : 5000) / parseInt(roi.totalMonthly)
                    : 0
                )} 个月
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
