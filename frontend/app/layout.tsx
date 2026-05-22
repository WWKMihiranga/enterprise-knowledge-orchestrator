import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Enterprise Knowledge Orchestrator",
  description:
    "Multi-agent intelligence over your ERP data and document repositories.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full">
      <body className="min-h-full antialiased bg-background text-foreground">
        {children}
      </body>
    </html>
  );
}
