import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CloudMatch | Workload Broker",
  description: "Compare cloud regions, enforce workload policies, and audit every allocation.",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
