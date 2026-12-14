import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Empty, Panel } from "@/components/ui/display";

export default function NotFound() {
  return (
    <Panel>
      <Empty title="This page does not exist" className="py-20" action={<Button asChild variant="primary"><Link href="/">Open the command centre</Link></Button>}>The address may be mistyped, or the page moved.</Empty>
    </Panel>
  );
}
