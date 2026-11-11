import React from "react";
import "./globals.css";
import { Sidebar } from "../components/layout/sidebar";

export const metadata = {
  title: "ORION — Autonomous AI Software Engineering Platform",
  description: "Orchestrated Repository Intelligence & Operations Network",
  icons: {
    icon: "/logo.png",
    shortcut: "/logo.png",
    apple: "/logo.png",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="bg-[#111113] text-[#f4f4f5] antialiased">
        <div className="flex h-screen w-screen overflow-hidden">
          <Sidebar />
          <main className="flex-1 flex flex-col h-full min-w-0 overflow-hidden bg-[#111113]">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
