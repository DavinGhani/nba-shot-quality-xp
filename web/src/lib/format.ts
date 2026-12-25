export function formatPct(val: number, digits = 1): string {
  return `${val.toFixed(digits)}%`;
}

export function formatSignedPp(val: number, digits = 1): string {
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(digits)} pp`;
}

export function formatSignedNum(val: number, digits = 1): string {
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(digits)}`;
}

export function formatXp(val: number): string {
  return val.toFixed(3);
}

export function formatClock(period: number, secondsRem: number): string {
  const mins = Math.floor(secondsRem / 60);
  const secs = Math.floor(secondsRem % 60);
  const pLabel = period <= 4 ? `Q${period}` : `OT${period - 4}`;
  return `${pLabel} ${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function formatActionLabel(raw: string): string {
  if (!raw) return "Jump Shot";
  return raw
    .split(" ")
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export function formatShortTimestamp(wibStr: string | null): string {
  if (!wibStr) return "Offline";
  // e.g. "2026-12-25 14:19:20 WIB" -> "Dec 25 · 14:19 WIB"
  const match = wibStr.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}:\d{2})/);
  if (!match) return wibStr;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const mIdx = Math.max(0, Math.min(11, Number(match[2]) - 1));
  return `${months[mIdx]} ${Number(match[3])} · ${match[4]} WIB`;
}

export function deltaColorClass(val: number): string {
  if (val > 0.05) return "text-[#059669]";
  if (val < -0.05) return "text-[#DC2626]";
  return "text-[#64748B]";
}
