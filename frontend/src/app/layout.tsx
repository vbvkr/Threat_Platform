import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { Shell } from "@/components/shell/shell";
import { ONLINE_DEMO } from "@/lib/online-demo";

import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: { default: "ThreatPlatform", template: "%s · ThreatPlatform" },
  description: "Network threat detection, investigation and intelligence",
};
export const viewport: Viewport = { themeColor: "#050708", colorScheme: "dark" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Read per request, so one build works against any local backend address. The online demonstration has no requests and no backend.
  if (!ONLINE_DEMO) await connection();
  const api = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
  const collapsed = !ONLINE_DEMO && (await cookies()).get("tp-sidebar")?.value === "collapsed";
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: `window.__TP_API__=${JSON.stringify(api).replace(/</g, "\\u003c")}` }} />
      </head>
      <body>
        <Providers>
          {/* Static pages know the filters in the address only in the browser. */}
          <Shell defaultCollapsed={collapsed}>{ONLINE_DEMO ? <Suspense>{children}</Suspense> : children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
