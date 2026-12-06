"use client";

import React, { useState, useEffect, useRef } from "react";
import Image from "next/image";
import Link from "next/link";
import dynamic from "next/dynamic";

const APP_URL = process.env.NEXT_PUBLIC_ORION_APP_URL || "http://localhost:3000";

const Globe = dynamic(
  () => import("../components/landing/globe").then((m) => m.Globe),
  {
    ssr: false,
    loading: () => <div className="w-full h-full" />,
  }
);

const COMPANY_LOGOS = [
  { name: "Google", url: "/landing/company-logos/google.svg", width: 92, height: 26 },
  { name: "Microsoft", url: "/landing/company-logos/microsoft.svg", width: 120, height: 24 },
  { name: "Samsung", url: "/landing/company-logos/samsung.svg", width: 116, height: 22 },
  { name: "Intel", url: "/landing/company-logos/intel.svg", width: 72, height: 26 },
  { name: "IBM", url: "/landing/company-logos/ibm.svg", width: 68, height: 24 },
  { name: "Oracle", url: "/landing/company-logos/oracle.svg", width: 120, height: 22 },
];
import {
  ChevronDown,
  Check,
  Copy,
  ExternalLink,
  Smartphone,
  Search,
  Zap,
  Plus,
  ArrowUp,
  FileText,
  Play,
  Edit3,
} from "lucide-react";

function MicrosoftLogo({ className = "w-3.5 h-3.5 shrink-0" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 21 21"
      fill="currentColor"
      className={className}
      aria-hidden="true"
    >
      <rect x="1" y="1" width="9" height="9" />
      <rect x="11" y="1" width="9" height="9" />
      <rect x="1" y="11" width="9" height="9" />
      <rect x="11" y="11" width="9" height="9" />
    </svg>
  );
}

export interface ColorTheme {
  id: string;
  name: string;
  hex: string;
  hoverHex: string;
  bgTint: string;
  borderTint: string;
}

const COLOR_THEMES: ColorTheme[] = [
  {
    id: "green",
    name: "Sage Green",
    hex: "#afc8a0",
    hoverHex: "#c2dcab",
    bgTint: "rgba(175, 200, 160, 0.15)",
    borderTint: "rgba(175, 200, 160, 0.35)",
  },
  {
    id: "terracotta",
    name: "Terracotta",
    hex: "#a35c3b",
    hoverHex: "#b86b46",
    bgTint: "rgba(163, 92, 59, 0.18)",
    borderTint: "rgba(163, 92, 59, 0.4)",
  },
  {
    id: "cyan",
    name: "Cyan",
    hex: "#6dc8c2",
    hoverHex: "#81dbd5",
    bgTint: "rgba(109, 200, 194, 0.18)",
    borderTint: "rgba(109, 200, 194, 0.4)",
  },
  {
    id: "rose",
    name: "Rose",
    hex: "#aa5169",
    hoverHex: "#be637c",
    bgTint: "rgba(170, 81, 105, 0.18)",
    borderTint: "rgba(170, 81, 105, 0.4)",
  },
  {
    id: "lavender",
    name: "Lavender",
    hex: "#b7a5e8",
    hoverHex: "#c8b7f7",
    bgTint: "rgba(183, 165, 232, 0.18)",
    borderTint: "rgba(183, 165, 232, 0.4)",
  },
];

export default function LandingPage() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const [copied, setCopied] = useState(false);
  const [downloadDropdown, setDownloadDropdown] = useState(false);
  const [fixedDownloadDropdown, setFixedDownloadDropdown] = useState(false);
  const [otherDropdown, setOtherDropdown] = useState(false);
  const [mobileDropdown, setMobileDropdown] = useState(false);
  const [themeColor, setThemeColor] = useState<ColorTheme>(COLOR_THEMES[0]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const raf = window.requestAnimationFrame(() => {
      const params = new URLSearchParams(window.location.search);
      const themeParam = params.get("theme");
      if (themeParam) {
        const found = COLOR_THEMES.find((t) => t.id === themeParam);
        if (found) setThemeColor(found);
      }
      if (params.get("scrolled") === "true") {
        if (containerRef.current) {
          containerRef.current.scrollTop = 350;
        }
        setScrolled(true);
      }
    });
    return () => window.cancelAnimationFrame(raf);
  }, []);

  const handleCopy = () => {
    navigator.clipboard.writeText("npm install -g orion");
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const isScrolled = e.currentTarget.scrollTop > 80;
    if (isScrolled !== scrolled) {
      setScrolled(isScrolled);
    }
    if (fixedDownloadDropdown) setFixedDownloadDropdown(false);
    if (downloadDropdown) setDownloadDropdown(false);
  };

  const scrollToTop = (e: React.MouseEvent) => {
    e.preventDefault();
    if (containerRef.current) {
      containerRef.current.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  useEffect(() => {
    const handleScrollPos = () => {
      const scrollPos =
        containerRef.current?.scrollTop ||
        window.scrollY ||
        document.documentElement.scrollTop ||
        0;
      setScrolled(scrollPos > 80);
    };

    const el = containerRef.current;
    if (el) {
      el.addEventListener("scroll", handleScrollPos, { passive: true });
    }
    window.addEventListener("scroll", handleScrollPos, { passive: true });
    handleScrollPos();

    return () => {
      if (el) el.removeEventListener("scroll", handleScrollPos);
      window.removeEventListener("scroll", handleScrollPos);
    };
  }, []);

  return (
    <div
      ref={containerRef}
      onScroll={handleScroll}
      className="w-full h-screen overflow-y-auto overflow-x-hidden bg-[#0a0b0c] text-[#f3f4f6] selection:text-black font-sans antialiased scroll-smooth"
      style={{
        "--theme-accent": themeColor.hex,
        "--theme-accent-hover": themeColor.hoverHex,
        "--theme-accent-tint": themeColor.bgTint,
        "--theme-accent-border": themeColor.borderTint,
      } as React.CSSProperties}
    >
      {/* Google font link for Plus Jakarta Sans */}
      <style jsx global>{`
        @import url("https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800;900&display=swap");
        .landing-font {
          font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont,
            sans-serif;
        }
        ::selection {
          background-color: var(--theme-accent, #afc8a0);
          color: #000000;
        }
        @keyframes trusted-companies-drift {
          0% {
            transform: translateX(-33.333%);
          }
          100% {
            transform: translateX(0);
          }
        }
        .trusted-companies-track {
          display: flex;
          align-items: center;
          width: max-content;
          animation: 26s linear infinite trusted-companies-drift;
        }
        .trusted-companies-track:hover {
          animation-play-state: paused;
        }
        .trusted-company-logo {
          height: 24px;
          background-color: #9aa0a6;
          transition: background-color 0.25s ease, opacity 0.25s ease, transform 0.2s ease;
          -webkit-mask-size: contain;
          -webkit-mask-repeat: no-repeat;
          -webkit-mask-position: center;
          mask-size: contain;
          mask-repeat: no-repeat;
          mask-position: center;
          display: inline-block;
          opacity: 0.85;
        }
        .trusted-company-logo:hover {
          background-color: #ffffff;
          opacity: 1;
          transform: scale(1.05);
        }
      `}</style>

      {/* ========================================================================= */}
      {/* ARCHITECTURAL SIDE GRIDS (freebuff.com exact measurements)                */}
      {/* ========================================================================= */}
      <div className="fixed inset-0 pointer-events-none z-0 overflow-hidden" aria-hidden="true">
        {/* Left gutter architectural grid */}
        <div className="absolute inset-y-0 left-0 right-[calc(50%+600px)] hidden min-[1240px]:block overflow-hidden">
          <div
            className="absolute inset-0 opacity-[0.055]"
            style={{
              backgroundImage: `
                linear-gradient(to right, rgba(255, 255, 255, 0.45) 1px, transparent 1px),
                linear-gradient(to bottom, rgba(255, 255, 255, 0.45) 1px, transparent 1px)
              `,
              backgroundSize: "48px 48px",
              backgroundPosition: "right top",
            }}
          />
          <div className="absolute inset-0 bg-gradient-to-r from-[#0a0b0c] via-transparent to-transparent opacity-80" />
        </div>

        {/* Right gutter architectural grid */}
        <div className="absolute inset-y-0 left-[calc(50%+600px)] right-0 hidden min-[1240px]:block overflow-hidden">
          <div
            className="absolute inset-0 opacity-[0.055]"
            style={{
              backgroundImage: `
                linear-gradient(to right, rgba(255, 255, 255, 0.45) 1px, transparent 1px),
                linear-gradient(to bottom, rgba(255, 255, 255, 0.45) 1px, transparent 1px)
              `,
              backgroundSize: "48px 48px",
              backgroundPosition: "left top",
            }}
          />
          <div className="absolute inset-0 bg-gradient-to-l from-[#0a0b0c] via-transparent to-transparent opacity-80" />
        </div>
      </div>

      {/* ========================================================================= */}
      {/* SCROLL-DOCKED BRAND & DOWNLOAD (freebuff.com docked gutter items)         */}
      {/* ========================================================================= */}
      <div
        className={`fixed top-0 left-0 right-0 z-50 transition-all duration-300 ${
          scrolled ? "opacity-100 translate-y-0 pointer-events-auto" : "opacity-0 -translate-y-2 pointer-events-none"
        }`}
        aria-hidden={!scrolled}
      >
        {/* Subtle blur bar for viewport widths < 1400px so logo & download stay legible */}
        <div className="absolute inset-0 bg-[#0a0b0c]/85 backdrop-blur-md border-b border-white/[0.08] min-[1400px]:hidden pointer-events-none" />

        <div className="w-full relative px-6 py-3.5 flex items-center justify-between min-[1400px]:block">
          {/* Left Brand Logo */}
          <Link
            href="/"
            onClick={scrollToTop}
            className="flex items-center gap-2 group cursor-pointer transition hover:opacity-90 min-[1400px]:absolute"
            style={{
              top: "20px",
              left: "max(24px, calc((100vw - 1200px) / 2 - 28px - 105px))",
            }}
            aria-label="Back to top"
          >
            <Image src="/logo.png" alt="ORION Logo" width={24} height={24} className="h-6 w-6 object-contain" />
            <span
              className="text-xl font-bold tracking-tight text-white transition"
              onMouseEnter={(e) => (e.currentTarget.style.color = themeColor.hex)}
              onMouseLeave={(e) => (e.currentTarget.style.color = "white")}
            >
              ORION
            </span>
          </Link>

          {/* Right Download Button */}
          <div
            className="relative min-[1400px]:absolute"
            style={{
              top: "18px",
              right: "max(24px, calc((100vw - 1200px) / 2 - 28px - 130px))",
            }}
          >
            <button
              onClick={() => setFixedDownloadDropdown(!fixedDownloadDropdown)}
              style={{ backgroundColor: themeColor.hex }}
              className="text-[#0a0b0c] font-semibold px-4 py-2 rounded-xl text-sm flex items-center gap-2 transition shadow-sm active:scale-95 hover:opacity-90"
            >
              <span>Download</span>
              <MicrosoftLogo className="w-3.5 h-3.5" />
            </button>

            {fixedDownloadDropdown && (
              <div className="absolute right-0 mt-2 w-56 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                <a
                  href="#download"
                  className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-white"
                  onClick={() => setFixedDownloadDropdown(false)}
                >
                  <span className="flex items-center gap-2">
                    <MicrosoftLogo className="w-3 h-3 text-[#9ca3af]" />
                    <span>Windows x64 (.exe)</span>
                  </span>
                  <span style={{ color: themeColor.hex }}>Latest</span>
                </a>
                <a
                  href="#download"
                  className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  onClick={() => setFixedDownloadDropdown(false)}
                >
                  <span>macOS Apple Silicon</span>
                </a>
                <a
                  href="#download"
                  className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  onClick={() => setFixedDownloadDropdown(false)}
                >
                  <span>macOS Intel</span>
                </a>
                <a
                  href="#download"
                  className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  onClick={() => setFixedDownloadDropdown(false)}
                >
                  <span>Linux .deb / .tar.gz</span>
                </a>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ========================================================================= */}
      {/* 1. TOP NAVIGATION BAR                                                     */}
      {/* ========================================================================= */}
      <header className="relative z-40 w-full bg-[#0a0b0c] border-b border-white/[0.09]">
        {/* Top edge border line across full viewport */}
        <div className="absolute top-0 left-0 right-0 h-px bg-white/[0.09]" />

        <div className="max-w-[1200px] mx-auto px-6 sm:px-8 h-16 flex items-center justify-between border-x border-white/[0.09] relative bg-[#0a0b0c]">
          {/* Bottom corner reticle markers at junction with hero (exact 8px x 8px) */}
          <div className="absolute -left-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          <div className="absolute -right-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />

          {/* Logo */}
          <Link href="/" className="flex items-center gap-2 group">
            <Image src="/logo.png" alt="ORION Logo" width={24} height={24} className="h-6 w-6 object-contain" />
            <span
              className="text-xl font-bold tracking-tight text-white transition hover:opacity-90"
              onMouseEnter={(e) => (e.currentTarget.style.color = themeColor.hex)}
              onMouseLeave={(e) => (e.currentTarget.style.color = "white")}
            >
              ORION
            </span>
          </Link>

          {/* Nav links */}
          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-[#9ca3af]">
            <a href="#terminal" className="hover:text-white transition">
              CLI
            </a>
            <a href="#features" className="hover:text-white transition">
              Website Builder
            </a>
            <a href="#features" className="hover:text-white transition">
              Cowork
            </a>
            <a href="#features" className="hover:text-white transition">
              Students
            </a>
            <a href="#advertise" className="hover:text-white transition">
              Advertise
            </a>
            <Link href={APP_URL} className="hover:text-white transition">
              Sign in
            </Link>

            {/* Top Download Button */}
            <div className="relative">
              <button
                onClick={() => setDownloadDropdown(!downloadDropdown)}
                style={{ backgroundColor: themeColor.hex }}
                className="text-[#0a0b0c] font-semibold px-4 py-2 rounded-xl text-sm flex items-center gap-2 transition shadow-sm active:scale-95 hover:opacity-90"
              >
                <span>Download</span>
                <MicrosoftLogo className="w-3.5 h-3.5" />
              </button>

              {downloadDropdown && (
                <div className="absolute right-0 mt-2 w-56 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                  <a
                    href="#download"
                    className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-white"
                  >
                    <span className="flex items-center gap-2">
                      <MicrosoftLogo className="w-3 h-3 text-[#9ca3af]" />
                      <span>Windows x64 (.exe)</span>
                    </span>
                    <span style={{ color: themeColor.hex }}>Latest</span>
                  </a>
                  <a
                    href="#download"
                    className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  >
                    <span>macOS Apple Silicon</span>
                  </a>
                  <a
                    href="#download"
                    className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  >
                    <span>macOS Intel</span>
                  </a>
                  <a
                    href="#download"
                    className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-[#9ca3af] hover:text-white"
                  >
                    <span>Linux .deb / .tar.gz</span>
                  </a>
                </div>
              )}
            </div>
          </nav>
        </div>
      </header>

      {/* ========================================================================= */}
      {/* 2. HERO SECTION                                                           */}
      {/* ========================================================================= */}
      <section className="relative pt-16 sm:pt-24 pb-16 px-6 sm:px-8 max-w-[1200px] mx-auto border-x border-white/[0.09] bg-[#0a0b0c] landing-font">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-end">
          {/* Left Title & CTAs */}
          <div className="lg:col-span-8 space-y-6 z-10">
            <h1 className="text-3xl sm:text-4xl md:text-5xl lg:text-[2.85rem] xl:text-[3.35rem] font-bold tracking-tight text-white leading-[1.18]">
              <span className="block whitespace-nowrap">
                Next-gen{" "}
                <span className="relative inline-block font-semibold" style={{ color: themeColor.hex }}>
                  autonomous AI
                  <svg
                    className="absolute -bottom-2 left-0 w-full h-3"
                    viewBox="0 0 250 15"
                    fill="none"
                    xmlns="http://www.w3.org/2000/svg"
                  >
                    <path
                      d="M3 11C60 3 180 3 247 11"
                      stroke={themeColor.hex}
                      strokeWidth="3.5"
                      strokeLinecap="round"
                    />
                  </svg>
                </span>{" "}
                agent
              </span>
              <span className="block whitespace-nowrap text-white">
                for software engineering.
              </span>
            </h1>
            <p className="text-lg text-[#9ca3af] font-normal">
              Build, debug, test, and automate — all in one workspace
            </p>
          </div>

          {/* Right Metrics with OmniCommerce Interactive 3D Globe */}
          <div className="lg:col-span-4 relative flex flex-col lg:items-end justify-end z-10 min-h-[140px]">
            {/* 3D Rotating Globe - positioned to the right with vertical rail cutting through, subtle opacity matching freebuff */}
            <div className="absolute top-6 sm:top-8 lg:top-10 -right-24 sm:-right-44 lg:-right-[300px] xl:-right-[320px] w-[540px] h-[540px] sm:w-[580px] sm:h-[580px] pointer-events-auto z-0 opacity-40 [mask-image:linear-gradient(to_bottom,black_65%,transparent)] [-webkit-mask-image:linear-gradient(to_bottom,black_65%,transparent)]">
              <Globe />
            </div>

            {/* Counter Badge */}
            <div className="text-left lg:text-right relative z-10 pointer-events-none mb-1">
              <div className="text-5xl sm:text-6xl font-bold tracking-tight text-white drop-shadow-md">
                827,047
              </div>
              <p className="text-sm text-[#9ca3af] font-medium mt-1">
                Trusted by users from
              </p>
            </div>
          </div>
        </div>

        {/* ========================================================================= */}
        {/* UNIFIED ROW: DOWNLOAD OPTIONS + COMPANY NAMES FLOATING LEFT TO RIGHT     */}
        {/* ========================================================================= */}
        <div className="flex flex-col lg:flex-row lg:items-center gap-4 sm:gap-6 w-full mt-6 mb-8 relative z-20">
          {/* Download Buttons on the left */}
          <div className="flex items-center gap-3 shrink-0">
            <a
              href="#download"
              style={{ backgroundColor: themeColor.hex }}
              className="text-[#0a0b0c] font-semibold px-6 py-3 rounded-xl text-sm flex items-center gap-2.5 transition shadow-sm active:scale-95 shrink-0 hover:opacity-90"
            >
              <span>Download for Windows</span>
              <MicrosoftLogo className="w-3.5 h-3.5" />
            </a>

            <div className="relative shrink-0">
              <button
                onClick={() => setOtherDropdown(!otherDropdown)}
                className="bg-[#141619] hover:bg-[#1c1f24] border border-[#23262c] text-[#9ca3af] hover:text-white px-4 py-3 rounded-xl text-sm flex items-center gap-2 transition"
              >
                <span>Other downloads</span>
                <ChevronDown className="w-4 h-4" />
              </button>

              {otherDropdown && (
                <div className="absolute left-0 mt-2 w-56 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                  <a
                    href="#download"
                    className="flex items-center justify-between px-4 py-2 hover:bg-[#1e2126] text-white"
                  >
                    <span className="flex items-center gap-2">
                      <MicrosoftLogo className="w-3 h-3 text-[#9ca3af]" />
                      <span>Windows x64 (.exe)</span>
                    </span>
                    <span className="text-[10px]" style={{ color: themeColor.hex }}>Latest</span>
                  </a>
                  <a
                    href="#download"
                    className="block px-4 py-2 hover:bg-[#1e2126] text-white"
                  >
                    macOS Apple Silicon (.dmg)
                  </a>
                  <a
                    href="#download"
                    className="block px-4 py-2 hover:bg-[#1e2126] text-white"
                  >
                    macOS Intel (.dmg)
                  </a>
                  <a
                    href="#download"
                    className="block px-4 py-2 hover:bg-[#1e2126] text-white"
                  >
                    Linux x64 (.deb / .rpm)
                  </a>
                </div>
              )}
            </div>
          </div>

          {/* Company Logos Beside Download Options - Floating Left to Right with lesser gap */}
          <div className="flex-1 min-w-0 overflow-hidden relative [mask-image:linear-gradient(90deg,transparent,black_6%,black_94%,transparent)] [-webkit-mask-image:linear-gradient(90deg,transparent,black_6%,black_94%,transparent)] py-1.5">
            <div className="trusted-companies-track flex items-center gap-8 sm:gap-9">
              {/* Iteration 1 */}
              {COMPANY_LOGOS.map((company, i) => (
                <span
                  key={`c1-${i}`}
                  title={company.name}
                  className="trusted-company-logo shrink-0"
                  style={{
                    width: company.width,
                    height: company.height,
                    WebkitMaskImage: `url('${company.url}')`,
                    maskImage: `url('${company.url}')`,
                  }}
                />
              ))}
              {/* Iteration 2 */}
              {COMPANY_LOGOS.map((company, i) => (
                <span
                  key={`c2-${i}`}
                  title={company.name}
                  className="trusted-company-logo shrink-0"
                  style={{
                    width: company.width,
                    height: company.height,
                    WebkitMaskImage: `url('${company.url}')`,
                    maskImage: `url('${company.url}')`,
                  }}
                />
              ))}
              {/* Iteration 3 */}
              {COMPANY_LOGOS.map((company, i) => (
                <span
                  key={`c3-${i}`}
                  title={company.name}
                  className="trusted-company-logo shrink-0"
                  style={{
                    width: company.width,
                    height: company.height,
                    WebkitMaskImage: `url('${company.url}')`,
                    maskImage: `url('${company.url}')`,
                  }}
                />
              ))}
            </div>
          </div>
        </div>

        {/* ========================================================================= */}
        {/* COLOR PALETTE SWATCHES (Interactive color switching from screenshot)      */}
        {/* ========================================================================= */}
        <div className="flex items-center gap-2.5 pb-3 pt-1 relative z-20">
          {COLOR_THEMES.map((theme) => {
            const isSelected = themeColor.id === theme.id;
            return (
              <button
                key={theme.id}
                type="button"
                onClick={() => setThemeColor(theme)}
                title={theme.name}
                aria-label={`Select ${theme.name} theme`}
                className={`w-5 h-5 sm:w-6 sm:h-6 rounded-lg transition-all duration-150 cursor-pointer ${
                  isSelected
                    ? "ring-2 ring-white/90 ring-offset-2 ring-offset-[#0a0b0c] scale-105"
                    : "opacity-80 hover:opacity-100 hover:scale-105"
                }`}
                style={{ backgroundColor: theme.hex }}
              />
            );
          })}
        </div>

        {/* ========================================================================= */}
        {/* HERO APP WINDOW MOCKUP                                                    */}
        {/* ========================================================================= */}
        <div className="relative z-20 w-full rounded-2xl sm:rounded-3xl border border-[#23262c] bg-[#111316] shadow-[0_30px_90px_-20px_rgba(0,0,0,0.95)] overflow-hidden">
          {/* Titlebar with window pills */}
          <div className="h-11 bg-[#14161a] border-b border-[#23262c] px-4 flex items-center justify-between">
            <div className="flex items-center gap-3 text-xs text-[#888d96]">
              <span className="cursor-pointer hover:text-white">←</span>
              <span className="cursor-pointer hover:text-white">→</span>
              <div className="h-3 w-px bg-[#26282e]" />
              <span className="cursor-pointer hover:text-white">◫</span>
              <span className="cursor-pointer hover:text-white">⊟</span>
              <span className="cursor-pointer hover:text-white">⊞</span>
            </div>

            {/* Top middle active tab */}
            <div className="flex items-center gap-2 bg-[#111316] px-4 py-1.5 rounded-t-lg border-t border-x border-[#23262c] text-xs font-medium text-white shadow-sm">
              <span>Dark mode toggle</span>
              <span className="text-[#888d96] text-[10px] ml-1.5 cursor-pointer hover:text-white">
                ✕
              </span>
            </div>

            <div className="flex items-center gap-3 text-[#888d96] text-xs">
              <span className="cursor-pointer hover:text-white">+</span>
              <span className="cursor-pointer hover:text-white">◫</span>
            </div>
          </div>

          {/* App Body: Left Sidebar + Center Execution */}
          <div className="grid grid-cols-1 md:grid-cols-12 min-h-[560px]">
            {/* Left Nav Strip & Tree */}
            <div className="md:col-span-3 bg-[#131518] border-r border-[#23262c] flex flex-col justify-between p-4 text-xs">
              <div className="space-y-4">
                <div className="flex items-center justify-between text-[#9ca3af]">
                  <div className="flex items-center gap-2">
                    <Image src="/logo.png" alt="ORION Logo" width={16} height={16} className="h-4 w-4 object-contain" />
                    <span className="font-bold text-white text-sm">ORION</span>
                  </div>
                  <Search className="w-3.5 h-3.5 cursor-pointer hover:text-white" />
                </div>

                <div className="flex items-center gap-2 text-white bg-[#1a1d22] px-3 py-2 rounded-lg cursor-pointer hover:bg-[#22252c] transition">
                  <Edit3 className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                  <span>New chat</span>
                </div>

                <div className="space-y-1.5 pt-2">
                  <div className="text-[11px] text-[#6b7280] uppercase tracking-wider font-semibold">
                    Projects
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 text-[#9ca3af] font-medium py-1">
                      <ChevronDown className="w-3 h-3 text-[#6b7280]" />
                      <span>acme-web</span>
                    </div>

                    <div className="pl-4 space-y-1">
                      <div className="bg-[#1c2026] text-white px-2.5 py-1.5 rounded-md flex items-center justify-between border border-[#2a2f38]">
                        <span className="truncate">Dark mode toggle</span>
                      </div>
                      <div className="text-[#888d96] hover:text-white px-2.5 py-1.5 rounded-md cursor-pointer transition truncate">
                        Fix the flaky auth test
                      </div>
                      <div className="text-[#888d96] hover:text-white px-2.5 py-1.5 rounded-md cursor-pointer transition truncate">
                        Rate limit the webhook
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Bottom user avatar */}
              <div className="flex items-center gap-2 pt-4 border-t border-[#23262c]">
                <div className="w-6 h-6 rounded-full bg-[#2a2f38] text-white flex items-center justify-center font-bold text-[10px]">
                  A
                </div>
                <span className="text-white text-xs font-medium">Account</span>
              </div>
            </div>

            {/* Center Agent Workspace & Stream */}
            <div className="md:col-span-9 p-6 flex flex-col justify-between bg-[#0e1013] space-y-5">
              {/* User Prompt Message Bubble (matches uploaded screenshot) */}
              <div className="flex justify-end pt-1 pb-1">
                <div className="bg-[#e4e7ec] hover:bg-white text-[#111316] font-medium text-xs sm:text-sm px-4 py-2 rounded-2xl shadow-sm transition cursor-default">
                  Add a dark mode toggle to the settings page
                </div>
              </div>

              {/* Step Sequence */}
              <div className="space-y-4">
                <div className="space-y-2 font-mono text-xs">
                  <div className="flex items-center justify-between text-[#9ca3af] py-1 border-b border-[#1c1f24]">
                    <div className="flex items-center gap-2">
                      <FileText className="w-3.5 h-3.5 text-[#888d96]" />
                      <span>Read src/lib/theme.ts</span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[#9ca3af] py-1 border-b border-[#1c1f24]">
                    <div className="flex items-center gap-2">
                      <Zap className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                      <span>Create src/components/theme-toggle.tsx</span>
                    </div>
                    <span className="text-[#6b7280]">&gt;</span>
                  </div>

                  <div className="flex items-center justify-between text-[#9ca3af] py-1 border-b border-[#1c1f24]">
                    <div className="flex items-center gap-2">
                      <Edit3 className="w-3.5 h-3.5 text-[#888d96]" />
                      <span>Edit src/lib/theme.ts</span>
                    </div>
                    <span className="text-[#6b7280]">&gt;</span>
                  </div>

                  <div className="flex items-center justify-between text-[#9ca3af] py-1 border-b border-[#1c1f24]">
                    <div className="flex items-center gap-2">
                      <Edit3 className="w-3.5 h-3.5 text-[#888d96]" />
                      <span>Edit src/app/settings/page.tsx</span>
                    </div>
                    <span className="text-[#6b7280]">&gt;</span>
                  </div>

                  <div className="flex items-center justify-between text-[#9ca3af] py-1">
                    <div className="flex items-center gap-2">
                      <Play className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                      <span>Run bun test</span>
                    </div>
                    <span className="font-semibold" style={{ color: themeColor.hex }}>
                      42 passed &gt;
                    </span>
                  </div>
                </div>

                {/* Explanation text */}
                <p className="text-sm text-[#d1d5db] leading-relaxed pt-2">
                  Added a theme toggle under{" "}
                  <code className="px-1.5 py-0.5 rounded text-xs font-mono" style={{ color: themeColor.hex, backgroundColor: themeColor.bgTint }}>
                    Settings → Appearance
                  </code>
                  . It follows the system theme by default and remembers an
                  explicit choice in{" "}
                  <code className="px-1.5 py-0.5 rounded text-xs font-mono" style={{ color: themeColor.hex, backgroundColor: themeColor.bgTint }}>
                    localStorage
                  </code>
                  .
                </p>

                {/* Files changed container */}
                <div className="rounded-xl border border-[#23262c] bg-[#14171b] p-3.5 text-xs space-y-2">
                  <div className="flex items-center justify-between text-[#9ca3af] font-medium">
                    <span>3 files changed</span>
                    <div className="flex items-center gap-2 font-mono">
                      <span style={{ color: themeColor.hex }}>+84</span>
                      <span className="text-[#ef4444]">-6</span>
                    </div>
                  </div>
                  <div className="space-y-1 font-mono text-[11px] text-[#9ca3af]">
                    <div className="flex items-center justify-between">
                      <span>src/app/settings/page.tsx</span>
                      <span style={{ color: themeColor.hex }}>+41 -4</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span>src/components/theme-toggle.tsx</span>
                      <span style={{ color: themeColor.hex }}>+25</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span>src/lib/theme.ts</span>
                      <span style={{ color: themeColor.hex }}>+18 -2</span>
                    </div>
                  </div>
                </div>

                {/* Sponsor / Ad Banner */}
                <div className="rounded-xl bg-white text-black p-3.5 flex items-center justify-between shadow-md">
                  <div>
                    <div className="font-bold text-xs tracking-tight text-black">
                      Your ad here
                    </div>
                    <div className="text-[11px] text-neutral-600">
                      Reach users as they work
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase bg-neutral-100 text-neutral-600 px-1.5 py-0.5 rounded">
                      Ad
                    </span>
                    <a
                      href="#advertise"
                      className="text-xs font-semibold hover:underline flex items-center gap-0.5"
                    >
                      <span>Advertise</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>
              </div>

              {/* Bottom Prompt Bar inside Mockup */}
              <div className="rounded-2xl border border-[#25282e] bg-[#14161a] p-3 space-y-2 shadow-inner">
                <input
                  type="text"
                  readOnly
                  placeholder="Type a message — / for commands, @ for threads or files"
                  className="w-full bg-transparent text-xs text-neutral-300 placeholder-neutral-500 outline-none"
                />
                <div className="flex items-center justify-between pt-1">
                  <div className="flex items-center gap-1.5 text-xs text-neutral-400 bg-[#1d2026] px-2.5 py-1 rounded-md">
                    <span>Claude Haiku 3.5</span>
                    <ChevronDown className="w-3 h-3" />
                  </div>
                  <div className="flex items-center gap-2">
                    <button className="text-neutral-400 hover:text-white p-1">
                      <Plus className="w-3.5 h-3.5" />
                    </button>
                    <Link
                      href={APP_URL}
                      className="w-6 h-6 rounded-full bg-neutral-200 text-black flex items-center justify-center transition"
                      style={{ backgroundColor: themeColor.hex }}
                      title="Launch app"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Section divider with corner reticle markers */}
        <div className="absolute bottom-0 left-0 right-0 border-b border-white/[0.09]">
          <div className="absolute top-0 right-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute top-0 left-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute -left-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          <div className="absolute -right-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
        </div>
      </section>

      {/* ========================================================================= */}
      {/* 3. SECTION: THE SMARTER WAY TO BUILD WITH AUTONOMOUS AI AGENTS            */}
      {/* ========================================================================= */}
      <section
        id="features"
        className="pt-[88px] pb-[40px] px-6 sm:px-8 max-w-[1200px] mx-auto border-x border-white/[0.09] bg-[#0a0b0c] landing-font relative"
      >
        <div className="max-w-[1040px] mx-auto space-y-[56px]">
          <h2
            id="home-features-title"
            className="text-[clamp(30px,3.4vw,44px)] font-medium tracking-[-0.045em] text-[#EBECEA] leading-[1.1] text-balance"
          >
            The smarter way to build
            <br />
            with autonomous AI agents
          </h2>

          <div className="flex flex-col gap-12 lg:gap-14">
            {/* Feature 1: Terminal Test Runner & Powerful AI Models */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Device Mockup */}
              <div
                className="relative aspect-[4/3] w-full max-w-[488px] mx-auto rounded-[28px] overflow-hidden bg-[#0c0d0f] border border-white/[0.16] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] p-4 sm:p-5 flex flex-col justify-between order-1 lg:order-1"
                style={{ isolation: "isolate" }}
              >
                {/* Ambient glow matching Freebuff .home-glow-art */}
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background:
                      "radial-gradient(ellipse 70% 60% at 78% 100%, ${themeColor.bgTint}, transparent 70%)",
                  }}
                />

                {/* Window controls & Tab */}
                <div className="flex items-center justify-between pb-2.5 border-b border-[#1c1f24] text-xs text-[#888d96]">
                  <div className="flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: themeColor.hex }} />
                    <span className="w-2.5 h-2.5 rounded-full bg-[#f4a261]" />
                    <span className="w-2.5 h-2.5 rounded-full bg-[#2a9d8f]" />
                  </div>
                  <div className="bg-[#181b20] px-3 py-0.5 rounded text-white text-[11px] font-medium">
                    Fix the flaky auth test ✕
                  </div>
                  <div className="w-10" />
                </div>

                {/* User question bubble */}
                <div className="flex justify-end pt-1">
                  <div className="bg-white text-black font-semibold text-[11px] px-3.5 py-2 rounded-2xl max-w-xs shadow-sm">
                    The auth test fails about one run in five
                  </div>
                </div>

                {/* Agent execution */}
                <div className="space-y-1.5 text-xs font-mono">
                  <div className="text-[10px] text-[#888d96]">Worked for 1m 12s ⌄</div>
                  <div className="flex items-center justify-between text-[#ef4444] text-[11px]">
                    <span>▶ Run bun test auth --repeat 20</span>
                    <span>4 failed &gt;</span>
                  </div>
                  <div className="text-[#9ca3af] text-[11px]">📄 Read tests/helpers/login.ts</div>
                  <div className="text-[#9ca3af] text-[11px]">✏️ Edit tests/helpers/login.ts ⌄</div>

                  {/* Code Diff Block */}
                  <div className="rounded-lg bg-[#060708] border border-[#212429] p-2.5 text-[10.5px] space-y-0.5">
                    <div className="text-[#888d96] pb-0.5">tests/helpers/login.ts +2 -1</div>
                    <div className="text-neutral-400">
                      export async function login(page, user) &#123;
                    </div>
                    <div className="bg-[#3b1219] text-[#f87171] px-1 rounded">
                      - await page.fill(&quot;#email&quot;, user.email)
                    </div>
                    <div className="bg-[#122e1a] text-[#86efac] px-1 rounded">
                      + await page.fill(&quot;#email&quot;, user.email)
                    </div>
                    <div className="bg-[#122e1a] text-[#86efac] px-1 rounded">
                      + await expect(page).toHaveCookie(&quot;session&quot;)
                    </div>
                    <div className="text-neutral-400">&#125;</div>
                  </div>

                  <div className="flex items-center justify-between pt-0.5 text-[11px]" style={{ color: themeColor.hex }}>
                    <span>▶ Run bun test auth --repeat 20</span>
                    <span className="font-bold">20 passed &gt;</span>
                  </div>
                </div>

                <p className="text-[11px] text-[#d1d5db] font-sans leading-relaxed pt-1">
                  The test typed the email before the session cookie landed. Waiting
                  on the cookie makes it deterministic.
                </p>
              </div>

              {/* Right: Copy description */}
              <div className="flex flex-col justify-center order-2 lg:order-2">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Powerful AI models, one workspace
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[38ch]">
                  Choose your preferred AI model to build, debug, and automate development workflows — all in one place.
                </p>
              </div>
            </article>

            {/* Feature 2: Your entire workflow, connected */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Copy */}
              <div className="flex flex-col justify-center order-2 lg:order-1">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Your entire workflow, connected
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[38ch]">
                  Manage coding sessions, track agent progress, inspect changes, and resume your work from one unified workspace.
                </p>
              </div>

              {/* Right: Dual Screen Desktop + Phone Mockup */}
              <div
                className="relative aspect-[4/3] w-full max-w-[488px] mx-auto rounded-[28px] overflow-hidden bg-[#0c0d0f] border border-white/[0.16] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] p-4 sm:p-5 flex flex-col justify-between order-1 lg:order-2"
                style={{ isolation: "isolate" }}
              >
                {/* Ambient glow */}
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background:
                      "radial-gradient(ellipse 70% 60% at 78% 100%, ${themeColor.bgTint}, transparent 70%)",
                  }}
                />

                <div className="flex items-center justify-between pb-2.5 border-b border-[#1c1f24] text-xs text-[#888d96]">
                  <div className="flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: themeColor.hex }} />
                    <span className="w-2.5 h-2.5 rounded-full bg-[#f4a261]" />
                  </div>
                  <div className="bg-[#181b20] px-3.5 py-0.5 rounded text-white text-[11px] font-medium">
                    Rate limit the webhook ✕
                  </div>
                  <div className="w-8" />
                </div>

                <div className="flex justify-end pt-1">
                  <div className="bg-white text-black font-semibold text-[11px] px-3.5 py-2 rounded-2xl max-w-sm shadow-sm">
                    Rate limit the Stripe webhook to 60 requests a minute
                  </div>
                </div>

                <p className="text-neutral-400 text-[11px] leading-relaxed pt-1">
                  Added a sliding-window limiter in{" "}
                  <code style={{ color: themeColor.hex }}>lib/rate-limit.ts</code>, keyed by
                  the Stripe account. Over the limit returns 429 with a Retry-After
                  header.
                </p>

                {/* Floating synced phone preview on bottom right */}
                <div className="flex justify-end pt-2">
                  <div className="w-56 rounded-2xl border border-neutral-700 bg-black p-3 space-y-1.5 shadow-2xl">
                    <div className="flex justify-between items-center text-[9px] text-neutral-400">
                      <span>9:41</span>
                      <span className="font-semibold" style={{ color: themeColor.hex }}>Synced</span>
                    </div>
                    <div className="bg-white text-black font-medium text-[9px] p-1.5 rounded-xl">
                      Add a test for the 429 path
                    </div>
                    <div className="text-[9px] text-neutral-300">
                      Done — webhook.test.ts sends 61 requests and asserts the last
                      one is rejected.
                    </div>
                  </div>
                </div>
              </div>
            </article>

            {/* Feature 3: Integrations Grid */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Integrations card */}
              <div
                className="relative aspect-[4/3] w-full max-w-[488px] mx-auto rounded-[28px] overflow-hidden bg-[#0c0d0f] border border-white/[0.16] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] p-4 sm:p-5 flex flex-col justify-between order-1 lg:order-1"
                style={{ isolation: "isolate" }}
              >
                {/* Ambient glow */}
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background:
                      "radial-gradient(ellipse 70% 60% at 78% 100%, ${themeColor.bgTint}, transparent 70%)",
                  }}
                />

                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div>
                      <h4 className="text-base font-bold text-white tracking-tight">
                        Integrations
                      </h4>
                      <p className="text-[11px] text-[#888d96]">
                        Connect your repositories and AI providers
                      </p>
                    </div>
                  </div>

                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-[#888d96] absolute left-3 top-2.5" />
                    <input
                      type="text"
                      readOnly
                      placeholder="Search integrations"
                      className="w-full bg-[#14161a] border border-[#26282e] rounded-xl pl-9 pr-3 py-1.5 text-xs text-white placeholder-neutral-500 outline-none"
                    />
                  </div>

                  {/* 3x3 Grid of integrations with exact logos */}
                  <div className="grid grid-cols-3 gap-2 pt-1">
                    {[
                      { name: "GitHub", connected: true, color: "text-white" },
                      { name: "Linear", connected: true, color: "text-[#5e6ad2]" },
                      { name: "Notion", connected: false, color: "text-white" },
                      { name: "Stripe", connected: false, color: "text-[#635bff]" },
                      { name: "Vercel", connected: false, color: "text-white" },
                      { name: "Supabase", connected: false, color: "text-[#3ecf8e]" },
                      { name: "Sentry", connected: false, color: "text-[#8a2be2]" },
                      { name: "PostHog", connected: false, color: "text-[#f97316]" },
                      { name: "Resend", connected: false, color: "text-white" },
                    ].map((item) => (
                      <div
                        key={item.name}
                        className="flex items-center justify-between p-2 rounded-xl bg-[#121417] border border-[#22252a] hover:border-[#383d45] transition cursor-pointer"
                      >
                        <div className="flex items-center gap-1.5">
                          <div className="w-4 h-4 rounded bg-[#1c1f24] flex items-center justify-center font-bold text-[9px]">
                            <span className={item.color}>{item.name[0]}</span>
                          </div>
                          <span className="text-[11px] font-semibold text-white">
                            {item.name}
                          </span>
                        </div>
                        {item.connected ? (
                          <Check className="w-3 h-3" style={{ color: themeColor.hex }} />
                        ) : (
                          <Plus className="w-3 h-3 text-[#888d96]" />
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Right: Copy */}
              <div className="flex flex-col justify-center order-2 lg:order-2">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Your repositories. Fully connected.
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[38ch]">
                  Connect GitHub to automate issue resolution, CI fixes, code reviews, and pull requests with intelligent AI agents.
                </p>
              </div>
            </article>

            {/* Feature 4: ORION in your pocket */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Copy & Mobile Download */}
              <div className="flex flex-col justify-center order-2 lg:order-1">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  ORION in your pocket
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[38ch]">
                  Kick off a task, review what changed and reply to the agent from your phone.
                </p>

                <div className="relative mt-[22px]">
                  <button
                    onClick={() => setMobileDropdown(!mobileDropdown)}
                    style={{ backgroundColor: themeColor.hex }}
                    className="text-[#0a0b0c] font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition shadow-sm active:scale-95 hover:opacity-90"
                  >
                    <Smartphone className="w-4 h-4" />
                    <span>Download for mobile</span>
                    <ChevronDown className="w-4 h-4 ml-1" />
                  </button>

                  {mobileDropdown && (
                    <div className="absolute left-0 mt-2 w-52 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                      <a
                        href="#ios"
                        className="block px-4 py-2 hover:bg-[#1e2126] text-white"
                      >
                        iOS App (App Store)
                      </a>
                      <a
                        href="#android"
                        className="block px-4 py-2 hover:bg-[#1e2126] text-white"
                      >
                        Android APK / Play Store
                      </a>
                    </div>
                  )}
                </div>
              </div>

              {/* Right: Realistic Phone Mockup inside 4:3 Glow Card */}
              <div
                className="relative aspect-[4/3] w-full max-w-[488px] mx-auto rounded-[28px] overflow-hidden bg-[#0c0d0f] border border-white/[0.16] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] p-4 flex items-center justify-center order-1 lg:order-2"
                style={{ isolation: "isolate" }}
              >
                {/* Ambient glow */}
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background:
                      "radial-gradient(ellipse 70% 60% at 78% 100%, ${themeColor.bgTint}, transparent 70%)",
                  }}
                />

                {/* iPhone Frame */}
                <div className="w-64 rounded-[2.2rem] border-2 border-neutral-700 bg-black p-3 space-y-2.5 shadow-2xl relative">
                  {/* Dynamic Island / Status Bar */}
                  <div className="flex justify-between items-center text-[10px] text-neutral-400 px-1.5 pt-0.5">
                    <span>9:41</span>
                    <div className="w-12 h-2.5 bg-neutral-900 rounded-full" />
                    <div className="flex items-center gap-1">
                      <span className="text-[9px]">5G</span>
                      <span className="w-3 h-1.5 border border-neutral-400 rounded-xs" />
                    </div>
                  </div>

                  {/* Chat Thread */}
                  <div className="space-y-2 pt-1">
                    <div className="flex justify-end">
                      <div className="bg-white text-black text-[10px] font-semibold px-3 py-1.5 rounded-2xl max-w-[190px] shadow-sm">
                        Add a dark mode toggle to settings
                      </div>
                    </div>

                    <div className="rounded-xl bg-[#14161a] border border-[#262930] p-2.5 space-y-1.5 text-xs">
                      <p className="text-neutral-300 text-[10px] leading-relaxed">
                        Added a toggle under Settings → Appearance. It follows the
                        system theme by default.
                      </p>

                      <div className="rounded-md bg-[#0e1013] border border-[#22252b] p-1.5 flex justify-between items-center text-[9px] font-mono">
                        <span className="text-neutral-400">3 files changed</span>
                        <span style={{ color: themeColor.hex }}>+84 -6</span>
                      </div>

                      <button className="w-full bg-white text-black font-bold text-[9px] py-1.5 rounded-lg transition shadow"
                        style={{ backgroundColor: themeColor.hex }}
                        >
                        Ship it
                      </button>
                    </div>

                    <p className="text-[8px] text-neutral-500 text-center pt-1">
                      Opened PR #142 and requested your review.
                    </p>
                  </div>
                </div>
              </div>
            </article>
          </div>
        </div>

        {/* Section divider with corner reticle markers */}
        <div className="absolute bottom-0 left-0 right-0 border-b border-white/[0.09]">
          <div className="absolute top-0 right-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute top-0 left-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute -left-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          <div className="absolute -right-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
        </div>
      </section>

      {/* ========================================================================= */}
      {/* 4. SECTION: AVAILABLE EVERYWHERE                                         */}
      {/* ========================================================================= */}
      <section className="py-24 px-6 sm:px-8 max-w-[1200px] mx-auto space-y-12 border-x border-white/[0.09] bg-[#0a0b0c] landing-font relative">
        <h2 className="text-4xl sm:text-6xl font-bold tracking-tight text-white">
          Available everywhere
        </h2>

        {/* 2x2 Matrix */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Card 1: Desktop */}
          <div className="rounded-2xl bg-[#111316] border border-[#23262c] p-8 flex flex-col justify-between hover:border-[#383d44] transition">
            <div className="space-y-1">
              <h4 className="text-2xl font-bold text-white">Desktop</h4>
              <p className="text-sm text-[#888d96]">macOS, Windows and Linux</p>
            </div>
            <div className="pt-8 flex flex-col items-start gap-2">
              <a
                href="#download"
                style={{ backgroundColor: themeColor.hex }}
                className="text-[#0a0b0c] font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition hover:opacity-90"
              >
                <span>Download for Windows</span>
                <MicrosoftLogo className="w-3.5 h-3.5" />
              </a>
              <button
                onClick={() => setOtherDropdown(!otherDropdown)}
                className="text-xs text-[#888d96] hover:text-white flex items-center gap-1 transition mt-1"
              >
                <span>Other downloads</span>
                <ChevronDown className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Card 2: Mobile */}
          <div className="rounded-2xl bg-[#111316] border border-[#23262c] p-8 flex flex-col justify-between hover:border-[#383d44] transition">
            <div className="space-y-1">
              <h4 className="text-2xl font-bold text-white">Mobile</h4>
              <p className="text-sm text-[#888d96]">iOS and Android</p>
            </div>
            <div className="pt-8 flex items-start">
              <button
                onClick={() => setMobileDropdown(!mobileDropdown)}
                style={{ backgroundColor: themeColor.hex }}
                className="text-[#0a0b0c] font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition hover:opacity-90"
              >
                <Smartphone className="w-4 h-4" />
                <span>Download for mobile</span>
                <ChevronDown className="w-3.5 h-3.5 ml-1" />
              </button>
            </div>
          </div>

          {/* Card 3: Terminal */}
          <div
            id="terminal"
            className="rounded-2xl bg-[#111316] border border-[#23262c] p-8 flex flex-col justify-between hover:border-[#383d44] transition"
          >
            <div className="space-y-1">
              <h4 className="text-2xl font-bold text-white">Terminal</h4>
              <p className="text-sm text-[#888d96]">
                In any shell, on any machine
              </p>
            </div>
            <div className="pt-8 space-y-2">
              <div className="flex items-center justify-between rounded-xl bg-[#08090a] border border-[#24272d] px-4 py-2.5 font-mono text-xs text-white">
                <span>npm install -g orion</span>
                <button
                  onClick={handleCopy}
                  className="flex items-center gap-1 text-[#888d96] hover:text-white transition ml-3"
                  title="Copy command"
                >
                  {copied ? (
                    <span className="flex items-center gap-1 font-semibold" style={{ color: themeColor.hex }}>
                      <Check className="w-3.5 h-3.5" /> Copied
                    </span>
                  ) : (
                    <span className="flex items-center gap-1">
                      <Copy className="w-3.5 h-3.5" /> Copy
                    </span>
                  )}
                </button>
              </div>
              <p className="text-[11px] text-[#6b7280]">
                Then run <code style={{ color: themeColor.hex }}>orion</code> in your
                project
              </p>
            </div>
          </div>

          {/* Card 4: Web */}
          <div className="rounded-2xl bg-[#111316] border border-[#23262c] p-8 flex flex-col justify-between hover:border-[#383d44] transition">
            <div className="space-y-1">
              <h4 className="text-2xl font-bold text-white">Web</h4>
              <p className="text-sm text-[#888d96]">Runs in your browser</p>
            </div>
            <div className="pt-8 flex items-start">
              <Link
                href={APP_URL}
                style={{ backgroundColor: themeColor.hex }}
                className="text-[#0a0b0c] font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition group shadow-sm active:scale-95 hover:opacity-90"
              >
                <span>Open in browser</span>
                <ExternalLink className="w-4 h-4 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition" />
              </Link>
            </div>
          </div>
        </div>

        {/* Section divider with corner reticle markers */}
        <div className="absolute bottom-0 left-0 right-0 border-b border-white/[0.09]">
          <div className="absolute top-0 right-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute top-0 left-full w-screen h-px bg-white/[0.09]" />
          <div className="absolute -left-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          <div className="absolute -right-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
        </div>
      </section>

      {/* ========================================================================= */}
      {/* 5. FOOTER & GIANT BRAND WATERMARK                                         */}
      {/* ========================================================================= */}
      <footer className="pt-16 pb-0 relative overflow-hidden bg-[#0a0b0c] landing-font">
        <div className="max-w-[1200px] mx-auto px-6 sm:px-8 border-x border-white/[0.09] flex flex-col sm:flex-row items-center justify-between gap-6 pb-12 relative text-sm text-[#888d96]">
          {/* Bottom corner reticle markers */}
          <div className="absolute -left-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          <div className="absolute -right-[4px] -bottom-[4px] w-2 h-2 rounded-[3px] border border-white/20 bg-[#0a0b0c] z-30" />
          {/* Left links */}
          <div className="flex items-center gap-6">
            <a href="#blog" className="hover:text-white transition">
              Blog
            </a>
            <a
              id="advertise"
              href="#advertise"
              className="hover:text-white transition"
            >
              Advertise
            </a>
            <a href="#terms" className="hover:text-white transition">
              Terms
            </a>
            <span className="text-neutral-700">|</span>
            <a href="#privacy" className="hover:text-white transition">
              Privacy
            </a>
          </div>

          {/* Right social icons */}
          <div className="flex items-center gap-5 text-neutral-400">
            <a
              href="https://discord.com"
              target="_blank"
              rel="noreferrer"
              className="hover:text-white transition"
              title="Discord"
            >
              <svg className="w-5 h-5 fill-current" viewBox="0 0 24 24">
                <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.929 1.793 8.18 1.793 12.061 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.894.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
              </svg>
            </a>
            <a
              href="https://github.com"
              target="_blank"
              rel="noreferrer"
              className="hover:text-white transition"
              title="GitHub"
            >
              <svg className="w-5 h-5 fill-current" viewBox="0 0 24 24">
                <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z"/>
              </svg>
            </a>
          </div>
        </div>

        {/* GIANT BLEED-OFF TYPOGRAPHIC WATERMARK */}
        <div className="mt-12 w-full select-none pointer-events-none flex justify-center overflow-hidden">
          <span className="text-[20vw] font-black tracking-tighter text-transparent bg-clip-text bg-gradient-to-b from-white/20 via-white/5 to-transparent leading-none whitespace-nowrap translate-y-12">
            ORION
          </span>
        </div>
      </footer>
    </div>
  );
}
