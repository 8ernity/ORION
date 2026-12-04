import React from "react";
import "./globals.css";
import { AuthProvider } from "../components/auth/AuthProvider";
import { AuthGate } from "../components/auth/AuthGate";
import { ThemeProvider } from "../components/theme/ThemeProvider";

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
      suppressHydrationWarning
      className="dark h-full w-full overflow-hidden"
      style={{
        backgroundColor: "var(--orion-bg, #0F0F11)",
        colorScheme: "dark",
        height: "100%",
        width: "100%",
        overflow: "hidden",
      }}
    >
      <head />
      <body
        className="antialiased h-full w-full overflow-hidden"
        style={{
          backgroundColor: "var(--orion-bg, #0F0F11)",
          color: "var(--orion-text, #EDEDED)",
          fontFamily: "var(--orion-font-family, 'Inter', sans-serif)",
          margin: 0,
          padding: 0,
          height: "100%",
          width: "100%",
          overflow: "hidden",
        }}
      >
        <AuthProvider>
          <ThemeProvider>
            <AuthGate>{children}</AuthGate>
          </ThemeProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
