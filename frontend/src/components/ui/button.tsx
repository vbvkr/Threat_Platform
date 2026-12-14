"use client";

import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle } from "lucide-react";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md border text-sm font-medium transition-colors select-none disabled:pointer-events-none disabled:opacity-45 aria-disabled:pointer-events-none aria-disabled:opacity-45 [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "border-accent/60 bg-accent text-[#04212a] hover:bg-[#5accdf]",
        secondary: "border-line-strong bg-raised text-ink hover:border-[#3a4a54] hover:bg-hover",
        ghost: "border-transparent bg-transparent text-soft hover:bg-hover hover:text-ink",
        danger: "border-critical/45 bg-critical/12 text-[#ff8097] hover:bg-critical/22",
        link: "h-auto border-transparent p-0 text-accent hover:text-[#7ddcec] hover:underline underline-offset-4",
      },
      size: { md: "h-8 px-3", sm: "h-7 px-2.5 text-xs", icon: "size-8 p-0", "icon-sm": "size-7 p-0" },
    },
    compoundVariants: [{ variant: "link", className: "h-auto px-0" }],
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps extends ComponentProps<"button">, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  busy?: boolean;
}

export function Button({ className, variant, size, asChild, busy, children, disabled, type = "button", ...props }: ButtonProps) {
  if (asChild) return <Slot.Root className={cn(buttonVariants({ variant, size }), className)} {...props}>{children}</Slot.Root>;
  return (
    <button type={type} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || busy} aria-busy={busy || undefined} {...props}>
      {busy && <LoaderCircle className="animate-spin" aria-hidden />}
      {children}
    </button>
  );
}
