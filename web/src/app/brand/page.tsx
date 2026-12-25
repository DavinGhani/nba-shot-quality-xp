import React from "react";
import { KpiCard } from "@/components/KpiCard";

const COLOR_TOKENS = [
  { name: "Arena Paper", hex: "#F8F7F4", role: "Page canvas", darkText: true },
  { name: "Card Surface", hex: "#FFFFFF", role: "Primary cards & tables", darkText: true },
  { name: "Chalk Inset", hex: "#F2F0EA", role: "Segmented tracks & inset inputs", darkText: true },
  { name: "Maple Hardwood", hex: "#F4E7D0", role: "NBA half-court playing floor", darkText: true },
  { name: "Obsidian Ink", hex: "#0F172A", role: "Headlines & primary metrics", darkText: false },
  { name: "NBA Rim Orange", hex: "#EA580C", role: "Basketball accent, hoop & league line", darkText: false },
  { name: "Court Navy", hex: "#1D4ED8", role: "Expected xFG% & active focus", darkText: false },
  { name: "Emerald Make", hex: "#059669", role: "Made shots, +Delta pp, +SHAP", darkText: false },
  { name: "Crimson Miss", hex: "#DC2626", role: "Missed shots, -Delta pp, -SHAP", darkText: false },
];

export default function BrandSpecimenPage() {
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[#E5E2DC] pb-4">
        <div>
          <p className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#EA580C]">
            Brand System
          </p>
          <h1 className="mt-0.5 text-2xl font-extrabold tracking-tight text-[#0F172A] sm:text-3xl">
            COURT·XP Visual Standard
          </h1>
        </div>
      </div>

      {/* Color Swatches */}
      <section className="space-y-3">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[#64748B]">
          Palette
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {COLOR_TOKENS.map((t) => (
            <div
              key={t.hex}
              className="flex items-center gap-3 rounded-xl border border-[#E5E2DC] bg-white p-3"
            >
              <div
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-[#E5E2DC] font-mono text-[11px] font-bold"
                style={{
                  backgroundColor: t.hex,
                  color: t.darkText ? "#0F172A" : "#FFFFFF",
                }}
              >
                Aa
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-bold text-[#0F172A]">{t.name}</span>
                  <code className="font-mono text-[11px] text-[#64748B]">{t.hex}</code>
                </div>
                <p className="mt-0.5 text-xs text-[#64748B]">{t.role}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Type Specimen */}
      <section className="space-y-3">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[#64748B]">
          Typography
        </h2>
        <div className="space-y-4 rounded-2xl border border-[#E5E2DC] bg-white p-5">
          <div>
            <span className="font-mono text-[11px] text-[#94A3B8]">
              Plus Jakarta Sans 800 · Display
            </span>
            <p className="mt-1 text-3xl font-extrabold tracking-tight text-[#0F172A]">
              Jamal Murray · DEN
            </p>
          </div>
          <div>
            <span className="font-mono text-[11px] text-[#94A3B8]">
              JetBrains Mono 700 · tabular-nums
            </span>
            <p className="mt-1 font-mono text-xl font-bold text-[#0F172A] tabular-nums">
              50.6% FG · <span className="text-[#1D4ED8]">43.6% xFG</span> ·{" "}
              <span className="text-[#059669]">+7.0 pp</span> ·{" "}
              <span className="text-[#D97706]">1.023 xP</span>
            </p>
          </div>
        </div>
      </section>

      {/* Live KPI Specimens */}
      <section className="space-y-3">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[#64748B]">
          Stat Tiles
        </h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <KpiCard
            label="Expected xFG%"
            value="43.6%"
            sublabel="Shot Selection"
            valueClassName="text-[#1D4ED8]"
            accent="navy"
          />
          <KpiCard
            label="Shot Making Δ"
            value="+7.0 pp"
            sublabel="FG% − xFG%"
            valueClassName="text-[#059669]"
            accent="emerald"
          />
          <KpiCard
            label="Below Expected"
            value="-4.1 pp"
            sublabel="FG% − xFG%"
            valueClassName="text-[#DC2626]"
            accent="crimson"
          />
          <KpiCard
            label="Points Added"
            value="+82.4"
            sublabel="Avg xP 1.023"
            valueClassName="text-[#059669]"
            accent="orange"
          />
        </div>
      </section>
    </div>
  );
}
