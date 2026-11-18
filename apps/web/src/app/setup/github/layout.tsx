import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "GitHub App setup | ORION",
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

export default function SetupLayout({ children }: { children: React.ReactNode }) {
  return children;
}
