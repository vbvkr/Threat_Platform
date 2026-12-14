"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import { useState, type ReactNode } from "react";
import { Toaster } from "sonner";

import { TooltipProvider } from "@/components/ui/overlay";
import { ApiError } from "@/lib/api";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({
      defaultOptions: {
        // A refused request stays refused. Only a lost connection or a server fault is worth one more try.
        queries: { staleTime: 10_000, refetchOnWindowFocus: false, retry: (n, e) => n < 1 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) },
      },
    }),
  );
  return (
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <TooltipProvider delayDuration={350}>{children}</TooltipProvider>
      </MotionConfig>
      <Toaster theme="dark" position="bottom-right" closeButton duration={6000}
        toastOptions={{ classNames: { toast: "!rounded-lg !border !border-line-strong !bg-raised !text-ink !shadow-pop !font-sans", description: "!text-dim whitespace-pre-line", closeButton: "!border-line-strong !bg-raised !text-soft" } }} />
    </QueryClientProvider>
  );
}
