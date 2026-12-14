"use client";

import { X } from "lucide-react";
import { AlertDialog, Dialog as RDialog, DropdownMenu as RMenu, Popover as RPopover, Tooltip as RTooltip } from "radix-ui";
import { useState, type ComponentProps, type ReactNode } from "react";

import { cn } from "@/lib/utils";

import { Button } from "./button";
import { Field, Input } from "./form";

const backdrop = "fixed inset-0 z-50 bg-black/65 backdrop-blur-[2px] animate-in";

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
}

function Header({ title, description }: { title: ReactNode; description?: ReactNode }) {
  return (
    <header className="flex items-start justify-between gap-4 border-b px-5 py-4">
      <div className="min-w-0">
        <RDialog.Title className="text-[0.9375rem] font-semibold text-ink">{title}</RDialog.Title>
        {description ? <RDialog.Description className="mt-1 text-sm text-dim">{description}</RDialog.Description> : <RDialog.Description className="sr-only">{title}</RDialog.Description>}
      </div>
      <RDialog.Close asChild><Button variant="ghost" size="icon-sm" aria-label="Close"><X /></Button></RDialog.Close>
    </header>
  );
}

export function Dialog({ open, onOpenChange, title, description, children, footer, className }: DialogProps) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className={backdrop} />
        <RDialog.Content className={cn("fixed left-1/2 top-1/2 z-50 flex max-h-[88vh] w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col rounded-lg border border-line-strong bg-card shadow-pop focus:outline-none", className)}>
          <Header title={title} description={description} />
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <footer className="flex flex-wrap items-center justify-end gap-2 border-t px-5 py-3">{footer}</footer>}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function Drawer({ open, onOpenChange, title, description, children, footer, className }: DialogProps) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className={backdrop} />
        <RDialog.Content className={cn("fixed inset-y-0 right-0 z-50 flex w-[min(32rem,100vw)] flex-col border-l border-line-strong bg-card shadow-pop animate-drawer focus:outline-none", className)}>
          <Header title={title} description={description} />
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <footer className="flex flex-wrap items-center justify-end gap-2 border-t px-5 py-3">{footer}</footer>}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

interface ConfirmProps {
  trigger: ReactNode;
  title: string;
  children: ReactNode;
  action: string;
  onConfirm: () => void;
  danger?: boolean;
  /** The user has to type this text first. For changes that cannot be undone in bulk. */
  phrase?: string;
}

export function Confirm({ trigger, title, children, action, onConfirm, danger = true, phrase }: ConfirmProps) {
  const [typed, setTyped] = useState("");
  return (
    <AlertDialog.Root onOpenChange={() => setTyped("")}>
      <AlertDialog.Trigger asChild>{trigger}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className={backdrop} />
        <AlertDialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-line-strong bg-card p-5 shadow-pop focus:outline-none">
          <AlertDialog.Title className="text-[0.9375rem] font-semibold">{title}</AlertDialog.Title>
          <AlertDialog.Description asChild><div className="mt-2 space-y-2 text-sm text-soft">{children}</div></AlertDialog.Description>
          {phrase && (
            <Field label={<>Type <span className="font-mono text-ink">{phrase}</span> to continue</>} className="mt-4">
              {(p) => <Input {...p} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="font-mono" />}
            </Field>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <AlertDialog.Cancel asChild><Button>Cancel</Button></AlertDialog.Cancel>
            <AlertDialog.Action asChild><Button variant={danger ? "danger" : "primary"} onClick={onConfirm} disabled={phrase !== undefined && typed !== phrase}>{action}</Button></AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

export function Popover({ trigger, children, className, align = "end", ...props }: { trigger: ReactNode; children: ReactNode; className?: string; align?: "start" | "center" | "end" } & ComponentProps<typeof RPopover.Root>) {
  return (
    <RPopover.Root {...props}>
      <RPopover.Trigger asChild>{trigger}</RPopover.Trigger>
      <RPopover.Portal>
        <RPopover.Content align={align} sideOffset={6} collisionPadding={12} className={cn("z-[60] w-80 rounded-lg border border-line-strong bg-raised p-4 shadow-pop animate-in focus:outline-none", className)}>{children}</RPopover.Content>
      </RPopover.Portal>
    </RPopover.Root>
  );
}

export interface MenuItem {
  label: ReactNode;
  icon?: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
}

export function Menu({ trigger, items, label }: { trigger: ReactNode; items: MenuItem[]; label?: string }) {
  return (
    <RMenu.Root>
      <RMenu.Trigger asChild>{trigger}</RMenu.Trigger>
      <RMenu.Portal>
        <RMenu.Content align="end" sideOffset={6} collisionPadding={12} className="z-[60] min-w-44 rounded-md border border-line-strong bg-raised p-1 shadow-pop animate-in">
          {label && <RMenu.Label className="px-2 py-1.5 text-xs text-dim">{label}</RMenu.Label>}
          {items.map((item, i) => (
            <RMenu.Item key={i} disabled={item.disabled} onSelect={item.onSelect} className={cn("flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-soft outline-none data-[disabled]:pointer-events-none data-[highlighted]:bg-hover data-[highlighted]:text-ink data-[disabled]:opacity-45 [&_svg]:size-3.5", item.danger && "text-[#ff8097] data-[highlighted]:text-[#ff8097]")}>
              {item.icon}{item.label}
            </RMenu.Item>
          ))}
        </RMenu.Content>
      </RMenu.Portal>
    </RMenu.Root>
  );
}

export const TooltipProvider = RTooltip.Provider;

export function Tip({ text, children, side = "top" }: { text: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  if (!text) return children;
  return (
    <RTooltip.Root>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content side={side} sideOffset={6} collisionPadding={10} className="z-[80] max-w-72 rounded-md border border-line-strong bg-raised px-2.5 py-1.5 text-xs text-soft shadow-pop animate-in">{text}</RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}
