"use client";
import * as React from "react";
import { Tooltip as T } from "radix-ui";
import { cn } from "@/lib/utils";

export const TooltipProvider = T.Provider;

export function Tip({ content, children, side = "top", kbd }: { content: React.ReactNode; children: React.ReactNode; side?: "top" | "bottom" | "left" | "right"; kbd?: string }) {
  return (
    <T.Root delayDuration={250}>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content
          side={side}
          sideOffset={6}
          className={cn(
            "z-50 flex items-center gap-2 rounded-md bg-foreground px-2 py-1 text-xs text-background shadow-lg animate-in fade-in-0 zoom-in-95",
          )}
        >
          {content}
          {kbd && <span className="rounded bg-background/20 px-1 font-mono text-[10px]">{kbd}</span>}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}
