"use client";
import * as React from "react";
import { cn } from "@/lib/utils";

export function Progress({ value, className, indeterminate, barClassName }: { value: number; className?: string; indeterminate?: boolean; barClassName?: string }) {
  return (
    <div className={cn("relative h-1.5 w-full overflow-hidden rounded-full bg-muted", className)}>
      <div
        className={cn(
          "h-full rounded-full bg-gradient-to-r from-primary to-fuchsia-500 transition-[width] duration-500 ease-out",
          indeterminate && "animate-pulse",
          barClassName,
        )}
        style={{ width: `${Math.max(2, Math.min(100, value * 100))}%` }}
      />
    </div>
  );
}
