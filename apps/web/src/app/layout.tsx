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
    <html
      lang="en"
      className="dark"
      style={{
        backgroundColor: "#171717",
        colorScheme: "dark",
      }}
    >
      <body
        className="bg-[#171717] text-[#F5F5F5] antialiased"
        style={{
          backgroundColor: "#171717",
          color: "#F5F5F5",
          fontFamily:
            '"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
          margin: 0,
          padding: 0,
        }}
      >
        <div className="flex h-screen w-screen overflow-hidden">
          <Sidebar />
          <main className="flex-1 flex flex-col h-full min-w-0 overflow-hidden bg-[#171717]">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
