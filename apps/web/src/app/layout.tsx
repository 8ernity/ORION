import React from "react";
import "./globals.css";
import { AuthProvider } from "../components/auth/AuthProvider";
import { AuthGate } from "../components/auth/AuthGate";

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
        <AuthProvider>
          <AuthGate>{children}</AuthGate>
        </AuthProvider>
      </body>
    </html>
  );
}
