"use client";

import { ArrowRight, CornerDownLeft, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { Dialog } from "radix-ui";
import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "@/lib/utils";

import { ALL_ITEMS } from "./navigation";

const IP = /^(\d{1,3}(\.\d{1,3}){3}|[0-9a-f]*:[0-9a-f:]+)$/i;

interface Entry {
  key: string;
  label: ReactNode;
  hint: string;
  href: string;
}

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [index, setIndex] = useState(0);
  const entries = useMemo<Entry[]>(() => {
    const q = text.trim();
    const pages = ALL_ITEMS.filter((i) => !q || `${i.label} ${i.group} ${i.about}`.toLowerCase().includes(q.toLowerCase())).map((i) => ({ key: i.href, label: i.label, hint: i.about, href: i.href }));
    if (!q) return pages;
    const enc = encodeURIComponent(q);
    if (IP.test(q)) {
      return [
        { key: "h", label: <>Hosts with address <b className="font-mono">{q}</b></>, hint: "Asset Inventory", href: `/assets?address=${enc}` },
        { key: "f", label: <>Flows of <b className="font-mono">{q}</b></>, hint: "Flow Inspector", href: `/flows?address=${enc}` },
        { key: "a", label: <>Alerts about <b className="font-mono">{q}</b></>, hint: "Alerts", href: `/alerts?address=${enc}` },
        { key: "t", label: <>Timeline of <b className="font-mono">{q}</b></>, hint: "Threat Timeline", href: `/timeline?address=${enc}` },
      ];
    }
    const records: Entry[] = /^\d+$/.test(q) ? [{ key: "flow", label: <>Open flow <b className="font-mono">{q}</b></>, hint: "Flow Inspector", href: `/flows/${q}` }] : [];
    return [
      ...pages, ...records,
      { key: "sa", label: <>Alerts containing “{q}”</>, hint: "Alerts", href: `/alerts?search=${enc}` },
      { key: "si", label: <>Investigations containing “{q}”</>, hint: "Investigations", href: `/investigations?search=${enc}` },
      { key: "sn", label: <>Incidents containing “{q}”</>, hint: "Incidents", href: `/incidents?search=${enc}` },
      { key: "sd", label: <>Datasets containing “{q}”</>, hint: "Datasets", href: `/datasets?search=${enc}` },
    ];
  }, [text]);

  const close = (next: boolean) => {
    onOpenChange(next);
    setText("");
    setIndex(0);
  };
  const go = (e: Entry | undefined) => {
    if (!e) return;
    close(false);
    router.push(e.href);
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const next = (index + (e.key === "ArrowDown" ? 1 : entries.length - 1)) % entries.length;
      setIndex(next);
      document.getElementById(`command-${next}`)?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") go(entries[index]);
  };

  return (
    <Dialog.Root open={open} onOpenChange={close}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 animate-in bg-black/65" />
        <Dialog.Content aria-describedby={undefined} className="fixed left-1/2 top-[14vh] z-50 w-[min(38rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-lg border border-line-strong bg-card shadow-pop focus:outline-none">
          <Dialog.Title className="sr-only">Search</Dialog.Title>
          <div className="flex items-center gap-3 border-b px-4">
            <Search className="size-4 text-dim" aria-hidden />
            <input autoFocus value={text} onChange={(e) => { setText(e.target.value); setIndex(0); }} onKeyDown={onKey} placeholder="A page, an IP address, a flow number or words from a title"
              role="combobox" aria-expanded aria-controls="command-list" aria-activedescendant={`command-${index}`} aria-label="Search" className="h-12 flex-1 bg-transparent text-sm text-ink placeholder:text-dim focus:outline-none" />
          </div>
          <ul id="command-list" role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-1.5">
            {entries.map((e, i) => (
              <li key={e.key} id={`command-${i}`} role="option" aria-selected={i === index} onMouseMove={() => setIndex(i)} onClick={() => go(e)} className={cn("flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2 text-sm text-soft", i === index && "bg-hover text-ink")}>
                <ArrowRight className="size-3.5 shrink-0 text-dim" aria-hidden />
                <span className="min-w-0 truncate">{e.label}</span>
                <span className="ml-auto hidden max-w-[55%] truncate text-xs text-dim sm:inline">{e.hint}</span>
                {i === index && <CornerDownLeft className="size-3 shrink-0 text-dim" aria-hidden />}
              </li>
            ))}
          </ul>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
