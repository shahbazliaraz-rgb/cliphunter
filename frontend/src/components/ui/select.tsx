"use client";
import * as React from "react";
import { Select as S } from "radix-ui";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export function Select({ value, onValueChange, options, className, placeholder }: {
  value: string; onValueChange: (v: string) => void; options: { value: string; label: React.ReactNode }[]; className?: string; placeholder?: string;
}) {
  return (
    <S.Root value={value} onValueChange={onValueChange}>
      <S.Trigger className={cn("flex h-9 w-full min-w-0 items-center justify-between gap-2 whitespace-nowrap [&>span]:truncate [&>span]:text-left rounded-md border bg-background/60 px-3 text-sm shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/30", className)}>
        <S.Value placeholder={placeholder} />
        <S.Icon><ChevronDown className="size-4 opacity-60" /></S.Icon>
      </S.Trigger>
      <S.Portal>
        <S.Content position="popper" sideOffset={4} className="z-50 max-h-72 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-lg border bg-popover shadow-xl">
          <S.Viewport className="p-1">
            {options.map((o) => (
              <S.Item key={o.value} value={o.value} className="relative flex cursor-default items-center rounded-md py-1.5 pl-7 pr-2 text-sm outline-none select-none data-[highlighted]:bg-accent">
                <S.ItemIndicator className="absolute left-2"><Check className="size-3.5" /></S.ItemIndicator>
                <S.ItemText>{o.label}</S.ItemText>
              </S.Item>
            ))}
          </S.Viewport>
        </S.Content>
      </S.Portal>
    </S.Root>
  );
}
