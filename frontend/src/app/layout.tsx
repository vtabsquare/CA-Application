import type { Metadata, Viewport } from "next";
import { Suspense } from "react";
import "./globals.css";
import { Shell } from "@/components/shell";

export const metadata: Metadata = { title: "VTAB CA360 AI", description: "Practice management, audit and compliance for Chartered Accountants" };
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0f2744" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Suspense>
          <Shell>{children}</Shell>
        </Suspense>
      </body>
    </html>
  );
}
