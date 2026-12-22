"use client";
import * as React from "react";
import { motion } from "framer-motion";
import { cn } from "@/lib/utils";

/** Pill toggle group with an animated active indicator. */
export function Segmented<T extends string>({ value, onChange, options, className, id }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: React.ReactNode; icon?: React.ReactNode }[]; className?: string; id: string;
}) {
  return (
    <div className={cn("relative inline-flex rounded-lg bg-muted p-1", className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          className={cn("relative z-10 flex flex-1 items-center whitespace-nowrap justify-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors [&_svg]:size-3.5",
            value === o.value ? "text-foreground" : "text-muted-foreground hover:text-foreground")}
        >
          {value === o.value && (
            <motion.span layoutId={`seg-${id}`} className="absolute inset-0 -z-10 rounded-md bg-background shadow-sm" transition={{ type: "spring", bounce: 0.2, duration: 0.35 }} />
          )}
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}
