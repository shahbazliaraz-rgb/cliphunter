import { Flame, Laugh, Angry, Heart, Crosshair, Skull, BookOpen, type LucideIcon } from "lucide-react";
import type { Category } from "./api";

export const CATEGORY: Record<Category, { color: string; icon: LucideIcon; label: string; emoji: string }> = {
  Hype: { color: "#f97316", icon: Flame, label: "Hype", emoji: "🔥" },
  Funny: { color: "#facc15", icon: Laugh, label: "Funny", emoji: "😂" },
  Rage: { color: "#ef4444", icon: Angry, label: "Rage", emoji: "😡" },
  Wholesome: { color: "#ec4899", icon: Heart, label: "Wholesome", emoji: "❤️" },
  Clutch: { color: "#22c55e", icon: Crosshair, label: "Clutch", emoji: "🎯" },
  Fail: { color: "#a855f7", icon: Skull, label: "Fail", emoji: "💀" },
  Story: { color: "#38bdf8", icon: BookOpen, label: "Story", emoji: "📖" },
};

export function categoryOf(c: string | null | undefined) {
  return CATEGORY[(c as Category) ?? "Hype"] ?? CATEGORY.Hype;
}

export const SIGNAL_COLORS: Record<string, string> = {
  audio: "#22d3ee",
  chat: "#a78bfa",
  transcript: "#f472b6",
  visual: "#fbbf24",
};

/** 0..1 → heat colour (deep indigo → violet → magenta → orange → yellow) */
export function heat(v: number): string {
  const stops: [number, [number, number, number]][] = [
    [0, [30, 27, 75]],
    [0.3, [109, 40, 217]],
    [0.55, [219, 39, 119]],
    [0.8, [249, 115, 22]],
    [1, [250, 204, 21]],
  ];
  v = Math.max(0, Math.min(1, v));
  for (let i = 1; i < stops.length; i++) {
    if (v <= stops[i][0]) {
      const [a, ca] = stops[i - 1];
      const [b, cb] = stops[i];
      const t = (v - a) / (b - a);
      const c = ca.map((x, k) => Math.round(x + (cb[k] - x) * t));
      return `rgb(${c[0]},${c[1]},${c[2]})`;
    }
  }
  return "rgb(250,204,21)";
}
