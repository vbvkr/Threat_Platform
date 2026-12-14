"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Empty, Panel } from "@/components/ui/display";

/** A fault in the page itself. Errors of the API are shown where they happen. */
export default function PageError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <Panel>
      <Empty title="This page could not be drawn" className="py-20" action={<><Button variant="primary" onClick={reset}>Try again</Button><Button asChild><Link href="/">Open the command centre</Link></Button></>}>
        Your stored data is not affected. <span className="mt-2 block font-mono text-xs">{error.message}</span>
      </Empty>
    </Panel>
  );
}
