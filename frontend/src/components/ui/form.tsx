"use client";

import { Check, ChevronDown, Search, X } from "lucide-react";
import { Checkbox as RCheckbox, Select as RSelect, Switch as RSwitch } from "radix-ui";
import { useId, type ComponentProps, type ReactNode } from "react";

import { cn } from "@/lib/utils";

const control =
  "w-full rounded-md border border-line-strong bg-base px-2.5 text-sm text-ink placeholder:text-dim/80 transition-colors hover:border-[#3a4a54] focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/25 disabled:opacity-50 aria-invalid:border-critical";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, "h-8", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea className={cn(control, "min-h-20 py-2 leading-5", className)} {...props} />;
}

export function SearchInput({ value, onChange, className, ...props }: Omit<ComponentProps<"input">, "onChange" | "value"> & { value: string; onChange: (v: string) => void }) {
  return (
    <div className={cn("relative", className)}>
      <Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-dim" aria-hidden />
      <Input value={value} onChange={(e) => onChange(e.target.value)} className="px-8" type="text" role="searchbox" {...props} />
      {value && (
        <button type="button" aria-label="Clear search" onClick={() => onChange("")} className="absolute right-2 top-2 rounded-sm p-0.5 text-dim hover:text-ink">
          <X className="size-3" />
        </button>
      )}
    </div>
  );
}

interface FieldProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  className?: string;
  required?: boolean;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}

/** Label, control, help and error, connected for assistive technology. */
export function Field({ label, hint, error, className, required, children }: FieldProps) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-xs font-medium text-soft">
        {label}
        {required && <span className="text-dim"> (required)</span>}
      </label>
      {children({ id, "aria-describedby": note ? `${id}-note` : undefined, "aria-invalid": error ? true : undefined })}
      {note && <p id={`${id}-note`} className={cn("text-xs text-dim", error && "text-[#ff8097]")}>{note}</p>}
    </div>
  );
}

export interface Option {
  value: string;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}

const NONE = "__none__";

interface SelectProps {
  value: string | undefined | null;
  onChange: (value: string) => void;
  options: Option[];
  placeholder?: string;
  /** Adds an entry that clears the choice. */
  clearable?: string;
  className?: string;
  disabled?: boolean;
  id?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}

export function Select({ value, onChange, options, placeholder = "Choose", clearable, className, ...props }: SelectProps) {
  return (
    <RSelect.Root value={value || (clearable ? NONE : "")} onValueChange={(v) => onChange(v === NONE ? "" : v)} disabled={props.disabled}>
      <RSelect.Trigger {...props} className={cn(control, "flex h-8 items-center justify-between gap-2 text-left data-[placeholder]:text-dim [&>span:first-child]:truncate", className)}>
        <RSelect.Value placeholder={placeholder} />
        <RSelect.Icon asChild><ChevronDown className="size-3.5 shrink-0 text-dim" /></RSelect.Icon>
      </RSelect.Trigger>
      <RSelect.Portal>
        <RSelect.Content position="popper" sideOffset={4} className="z-[70] max-h-[min(22rem,var(--radix-select-content-available-height))] min-w-(--radix-select-trigger-width) max-w-[26rem] overflow-hidden rounded-md border border-line-strong bg-raised shadow-pop animate-in">
          <RSelect.Viewport className="p-1">
            {clearable && <SelectItem value={NONE}>{clearable}</SelectItem>}
            {options.map((o) => <SelectItem key={o.value} value={o.value} hint={o.hint} disabled={o.disabled}>{o.label}</SelectItem>)}
            {options.length === 0 && <p className="px-2 py-1.5 text-xs text-dim">Nothing to choose from yet</p>}
          </RSelect.Viewport>
        </RSelect.Content>
      </RSelect.Portal>
    </RSelect.Root>
  );
}

function SelectItem({ value, children, hint, disabled }: { value: string; children: ReactNode; hint?: ReactNode; disabled?: boolean }) {
  return (
    <RSelect.Item value={value} disabled={disabled} className="relative flex cursor-pointer flex-col rounded-sm py-1.5 pl-2 pr-7 text-sm text-soft outline-none data-[disabled]:pointer-events-none data-[highlighted]:bg-hover data-[highlighted]:text-ink data-[state=checked]:text-ink data-[disabled]:opacity-45">
      <RSelect.ItemText>{children}</RSelect.ItemText>
      {hint && <span className="text-xs text-dim">{hint}</span>}
      <RSelect.ItemIndicator className="absolute right-2 top-2"><Check className="size-3.5 text-accent" /></RSelect.ItemIndicator>
    </RSelect.Item>
  );
}

export function Checkbox({ className, ...props }: ComponentProps<typeof RCheckbox.Root>) {
  return (
    <RCheckbox.Root className={cn("flex size-4 shrink-0 items-center justify-center rounded-sm border border-line-strong bg-base transition-colors hover:border-dim data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=indeterminate]:border-accent disabled:opacity-45", className)} {...props}>
      <RCheckbox.Indicator>
        {props.checked === "indeterminate" ? <span className="block h-0.5 w-2 rounded bg-accent" /> : <Check className="size-3 text-[#04212a]" strokeWidth={3} />}
      </RCheckbox.Indicator>
    </RCheckbox.Root>
  );
}

export function CheckField({ label, hint, className, ...props }: ComponentProps<typeof RCheckbox.Root> & { label: ReactNode; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className={cn("flex items-start gap-2.5", className)}>
      <Checkbox id={id} className="mt-0.5" aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
      <div className="min-w-0">
        <label htmlFor={id} className="cursor-pointer text-sm text-ink">{label}</label>
        {hint && <p id={`${id}-hint`} className="text-xs text-dim">{hint}</p>}
      </div>
    </div>
  );
}

export function Switch({ className, ...props }: ComponentProps<typeof RSwitch.Root>) {
  return (
    <RSwitch.Root className={cn("inline-flex h-4.5 w-8 shrink-0 items-center rounded-full border border-line-strong bg-base p-0.5 transition-colors data-[state=checked]:border-accent/60 data-[state=checked]:bg-accent-deep disabled:opacity-45", className)} {...props}>
      <RSwitch.Thumb className="block size-3 rounded-full bg-dim transition-transform data-[state=checked]:translate-x-3.5 data-[state=checked]:bg-ink" />
    </RSwitch.Root>
  );
}
