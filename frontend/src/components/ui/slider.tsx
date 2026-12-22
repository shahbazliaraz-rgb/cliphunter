"use client";
import * as React from "react";
import { Slider as S } from "radix-ui";
import { cn } from "@/lib/utils";

export function Slider({ className, ...props }: React.ComponentProps<typeof S.Root>) {
  const values = props.value ?? props.defaultValue ?? [0];
  return (
    <S.Root className={cn("relative flex w-full touch-none items-center select-none data-[disabled]:opacity-50 h-5", className)} {...props}>
      <S.Track className="relative h-1.5 w-full grow overflow-hidden rounded-full bg-muted">
        <S.Range className="absolute h-full bg-gradient-to-r from-primary/70 to-primary" />
      </S.Track>
      {values.map((_, i) => (
        <S.Thumb
          key={i}
          className="block size-4 rounded-full border-2 border-primary bg-background shadow transition-transform hover:scale-110 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-ring/30"
        />
      ))}
    </S.Root>
  );
}
