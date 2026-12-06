import React from "react";
import "./globals.css";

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
        backgroundColor: "#0a0b0c",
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
          backgroundColor: "#0a0b0c",
          color: "#f3f4f6",
          fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
          margin: 0,
          padding: 0,
          height: "100%",
          width: "100%",
          overflow: "hidden",
        }}
      >
        {children}
      </body>
    </html>
  );
}
