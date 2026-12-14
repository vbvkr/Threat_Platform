import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Empty, Panel } from "@/components/ui/display";
import { ONLINE_DEMO } from "@/lib/online-demo";

export default function NotFound() {
  return (
    <Panel>
      <Empty title="This page does not exist" className="py-20" action={<Button asChild variant="primary"><Link href="/">Open the command centre</Link></Button>}>{ONLINE_DEMO ? "The address may be mistyped, or the record is not part of the online demonstration." : "The address may be mistyped, or the page moved."}</Empty>
    </Panel>
  );
}
