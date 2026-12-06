"use client";

import React, { useState, useEffect, useRef } from "react";
import Image from "next/image";
import Link from "next/link";
import dynamic from "next/dynamic";
import {
  AutonomousCiMonitorView,
  IntegrationsCredentialsView,
  SecurityCommandCenterView,
  type ColorTheme,
} from "../components/landing/DashboardScreens";

const WEB_APP_URL = "https://orion-8ernity.onrender.com";
const WINDOWS_DOWNLOAD_URL =
  "https://github.com/8ernity/ORION/releases/download/v0.1.0/ORION_0.1.0_x64-setup.exe";
const APP_URL = process.env.NEXT_PUBLIC_ORION_APP_URL || WEB_APP_URL;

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
  Activity,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  Folder,
  FolderGit2,
  GitPullRequest,
  House,
  MessageSquare,
  Mic,
  PanelLeftClose,
  Plug,
  Plus,
  RotateCw,
  Search,
  Settings,
  ShieldCheck,
  Smartphone,
  SquarePen,
  Terminal,
  Workflow,
  XCircle,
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

const COLOR_THEMES: ColorTheme[] = [
  {
    id: "green",
    name: "Neon Lime",
    hex: "#95ff14",
    hoverHex: "#a8ff3d",
    bgTint: "rgba(149, 255, 20, 0.14)",
    borderTint: "rgba(149, 255, 20, 0.38)",
    onAccentHex: "#0A1005",
  },
  {
    id: "orange",
    name: "Flame Red-Orange",
    hex: "#ff3705",
    hoverHex: "#ff5c33",
    bgTint: "rgba(255, 55, 5, 0.15)",
    borderTint: "rgba(255, 55, 5, 0.42)",
    onAccentHex: "#FFFFFF",
  },
  {
    id: "cyan",
    name: "Electric Cyan",
    hex: "#14f5d0",
    hoverHex: "#45f8dc",
    bgTint: "rgba(20, 245, 208, 0.14)",
    borderTint: "rgba(20, 245, 208, 0.38)",
    onAccentHex: "#061311",
  },
  {
    id: "violet",
    name: "Orchid Violet",
    hex: "#c680ff",
    hoverHex: "#d49eff",
    bgTint: "rgba(198, 128, 255, 0.15)",
    borderTint: "rgba(198, 128, 255, 0.40)",
    onAccentHex: "#12061C",
  },
  {
    id: "yellow",
    name: "Volt Yellow",
    hex: "#eeff00",
    hoverHex: "#f3ff47",
    bgTint: "rgba(238, 255, 0, 0.14)",
    borderTint: "rgba(238, 255, 0, 0.38)",
    onAccentHex: "#101202",
  },
];

export default function LandingPage() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const [copied, setCopied] = useState(false);
  const [downloadDropdown, setDownloadDropdown] = useState(false);
  const [fixedDownloadDropdown, setFixedDownloadDropdown] = useState(false);
  const [themeColor, setThemeColor] = useState<ColorTheme>(COLOR_THEMES[0]);
  const [heroView, setHeroView] = useState<"chat" | "security" | "ci" | "integrations">("chat");
  const [heroDiffOpen, setHeroDiffOpen] = useState(false);
  const [heroPrStatus, setHeroPrStatus] = useState<"pending" | "approved" | "rejected">("pending");
  const [heroWorkedOpen, setHeroWorkedOpen] = useState(false);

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
            <Image src="/logo.png" alt="ORION Logo" width={24} height={24} className="h-6 w-6 object-contain shrink-0" />
            <Image
              src="/orion-text-logo.png"
              alt="ORION"
              width={132}
              height={45}
              className="h-8 w-auto object-contain"
              priority
            />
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
              style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
              className="font-semibold px-4 py-2 rounded-xl text-sm flex items-center gap-2 transition shadow-sm active:scale-95 hover:opacity-90"
            >
              <span>Download</span>
              <MicrosoftLogo className="w-3.5 h-3.5" />
            </button>

            {fixedDownloadDropdown && (
              <div className="absolute right-0 mt-2 w-56 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                <a
                  href={WINDOWS_DOWNLOAD_URL}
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
          <Link href="/" className="flex items-center gap-2 group transition hover:opacity-90">
            <Image src="/logo.png" alt="ORION Logo" width={26} height={26} className="h-6 w-6 object-contain shrink-0" />
            <Image
              src="/orion-text-logo.png"
              alt="ORION"
              width={146}
              height={50}
              className="h-9 w-auto object-contain"
              priority
            />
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
                style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
                className="font-semibold px-4 py-2 rounded-xl text-sm flex items-center gap-2 transition shadow-sm active:scale-95 hover:opacity-90"
              >
                <span>Download</span>
                <MicrosoftLogo className="w-3.5 h-3.5" />
              </button>

              {downloadDropdown && (
                <div className="absolute right-0 mt-2 w-56 bg-[#141619] border border-[#23262c] rounded-xl shadow-2xl py-2 z-50 text-xs">
                  <a
                    href={WINDOWS_DOWNLOAD_URL}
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
              href={WINDOWS_DOWNLOAD_URL}
              style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
              className="font-semibold px-6 py-3 rounded-xl text-sm flex items-center gap-2.5 transition shadow-sm active:scale-95 shrink-0 hover:opacity-90"
            >
              <span>Download for Windows</span>
              <MicrosoftLogo className="w-3.5 h-3.5" />
            </a>

            <a
              href={WEB_APP_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="bg-[#141619] hover:bg-[#1c1f24] border border-[#23262c] text-[#9ca3af] hover:text-white px-4 py-3 rounded-xl text-sm flex items-center gap-2 transition shrink-0"
            >
              <span>Use in web</span>
              <ExternalLink className="w-4 h-4" />
            </a>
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
        {/* HERO APP WINDOW MOCKUP — ORION CONTROL PLANE & DRAFT PR WORKSPACE         */}
        {/* ========================================================================= */}
        <div className="relative z-20 w-full rounded-2xl sm:rounded-3xl border border-[#24262B] bg-[#0F0F11] shadow-[0_30px_90px_-20px_rgba(0,0,0,0.95)] overflow-hidden text-left">
          <div className="flex min-h-[590px]">
            {/* 1. Primary Navigation Rail */}
            <aside className="w-[46px] shrink-0 bg-[#131315] border-r border-[#242529] flex flex-col items-center justify-between py-2.5">
              <div className="flex flex-col items-center gap-1 w-full px-1.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg mb-1">
                  <Image
                    src="/logo.png"
                    alt="ORION"
                    width={22}
                    height={22}
                    className="h-[22px] w-[22px] object-contain"
                  />
                </div>
                {[
                  { Icon: House, label: "Home", view: "chat" as const },
                  { Icon: FolderGit2, label: "Repositories", view: null },
                  { Icon: Workflow, label: "CI Monitor", view: "ci" as const },
                  { Icon: Activity, label: "Mission Control", view: null },
                  { Icon: GitPullRequest, label: "Pull Requests", view: null },
                  { Icon: ShieldCheck, label: "Security", view: "security" as const },
                  { Icon: Plug, label: "Integrations", view: "integrations" as const },
                ].map(({ Icon, label, view }) => {
                  const active = view !== null && heroView === view;
                  return (
                    <button
                      key={label}
                      type="button"
                      aria-label={label}
                      title={label}
                      onClick={view ? () => setHeroView(view) : undefined}
                      style={
                        active
                          ? {
                              backgroundColor: themeColor.bgTint,
                              borderColor: themeColor.borderTint,
                              color: themeColor.hex,
                            }
                          : undefined
                      }
                      className={`flex h-8 w-8 items-center justify-center rounded-lg border transition cursor-pointer ${
                        active
                          ? ""
                          : "border-transparent text-[#8E929B] hover:text-white hover:bg-[#1E1F24]"
                      }`}
                    >
                      <Icon className="w-4 h-4 stroke-[1.75]" />
                    </button>
                  );
                })}
              </div>

              <div className="flex flex-col items-center gap-2.5 pb-1">
                <button
                  type="button"
                  aria-label="Settings"
                  className="flex h-8 w-8 items-center justify-center rounded-lg text-[#8E929B] hover:text-white hover:bg-[#1E1F24] transition"
                >
                  <Settings className="w-4 h-4 stroke-[1.75]" />
                </button>
                <div className="h-6 w-6 rounded-full bg-[#242730] border border-[#323642] flex items-center justify-center text-[10px] font-semibold text-[#D1D5DB]">
                  O
                </div>
              </div>
            </aside>

            {/* 2. Secondary Conversations & Repositories Sidebar */}
            <aside className="hidden md:flex w-[244px] shrink-0 bg-[#171719] border-r border-[#242529] flex-col justify-between">
              <div className="flex flex-col min-h-0">
                {/* Workspace header */}
                <div className="h-11 px-3 border-b border-[#242529] flex items-center justify-between text-xs">
                  <button
                    type="button"
                    className="flex items-center gap-1.5 font-semibold text-[#EDEDED] truncate hover:text-white transition"
                  >
                    <span className="truncate">ORION Workspace</span>
                    <ChevronDown className="w-3.5 h-3.5 text-[#8E929B] shrink-0" />
                  </button>
                  <div className="flex items-center gap-1.5 text-[#8E929B]">
                    <Search className="w-3.5 h-3.5 hover:text-white cursor-pointer" />
                    <PanelLeftClose className="w-3.5 h-3.5 hover:text-white cursor-pointer" />
                  </div>
                </div>

                {/* New task button */}
                <div className="p-3 pb-2">
                  <Link
                    href={APP_URL}
                    style={{ borderColor: themeColor.borderTint }}
                    className="w-full flex items-center gap-2 rounded-lg bg-[#1F2024] hover:bg-[#27282D] border px-3 py-2 text-xs font-medium text-[#EDEDED] transition"
                  >
                    <SquarePen className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                    <span>New task</span>
                  </Link>
                </div>

                {/* Conversations list */}
                <div className="px-3 pt-2 pb-3 space-y-1">
                  <div className="flex items-center justify-between px-1 pb-1 text-[11px] font-medium text-[#8E929B]">
                    <span>Conversations</span>
                    <span>4</span>
                  </div>
                  {[
                    { title: "Find vulnerabilities in the repo.", active: true },
                    { title: "Audit dependency lockfiles", active: false },
                    { title: "Verify auth token guards", active: false },
                    { title: "Review workflow SHA pins", active: false },
                  ].map((item) => (
                    <div
                      key={item.title}
                      style={
                        item.active
                          ? {
                              backgroundColor: themeColor.bgTint,
                              borderColor: themeColor.borderTint,
                            }
                          : undefined
                      }
                      className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs truncate cursor-pointer border transition ${
                        item.active
                          ? "text-white font-medium"
                          : "border-transparent text-[#9CA0A8] hover:text-white hover:bg-[#202126]"
                      }`}
                    >
                      <MessageSquare
                        className="w-3.5 h-3.5 shrink-0"
                        style={item.active ? { color: themeColor.hex } : undefined}
                      />
                      <span className="truncate">{item.title}</span>
                    </div>
                  ))}
                </div>

                {/* Repositories list */}
                <div className="px-3 pt-3 border-t border-[#242529] space-y-1">
                  <div className="flex items-center justify-between px-1 pb-1 text-[11px] font-medium text-[#8E929B]">
                    <span>Repositories (12)</span>
                    <Plus className="w-3.5 h-3.5 hover:text-white cursor-pointer" />
                  </div>
                  {[
                    "8ernity/CycloNet",
                    "8ernity/ORION",
                    "8ernity/sentinel-api",
                    "8ernity/nexus-web",
                    "8ernity/edge-proxy",
                    "8ernity/audit-cli",
                  ].map((repo) => (
                    <div
                      key={repo}
                      className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 text-[11.5px] text-[#A4A8B0] hover:text-white hover:bg-[#202126] cursor-pointer transition"
                    >
                      <span className="flex items-center gap-2 truncate">
                        <Folder className="w-3.5 h-3.5 shrink-0 text-[#8E929B]" />
                        <span className="truncate">{repo}</span>
                      </span>
                      <span className="text-[10px] text-[#6B707B] font-mono shrink-0">main</span>
                    </div>
                  ))}
                  <div className="flex items-center gap-1 px-1.5 pt-1 text-[11px] text-[#8E929B] hover:text-white cursor-pointer">
                    <ChevronRight className="w-3 h-3" />
                    <span>Show all (12)</span>
                  </div>
                </div>
              </div>

              {/* Bottom status footer */}
              <div className="px-3 py-2 border-t border-[#242529] flex items-center justify-between text-[11px] text-[#8E929B]">
                <span className="flex items-center gap-1.5">
                  <span
                    className="h-2 w-2 rounded-full transition-colors"
                    style={{ backgroundColor: themeColor.hex }}
                  />
                  <span>Sandbox ready</span>
                </span>
                <span className="font-mono text-[10px] text-[#6B707B]">v0.3.0</span>
              </div>
            </aside>

            {/* 3. Main Agent Workspace */}
            <div className="flex-1 min-w-0 bg-[#0F0F11] flex flex-col justify-between">
              {/* Top Session Header */}
              <div className="h-11 px-4 border-b border-[#242529] flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-xs font-medium text-[#E5E7EB] truncate">
                  <SquarePen className="w-3.5 h-3.5 shrink-0" style={{ color: themeColor.hex }} />
                  <span className="truncate">
                    {heroView === "security"
                      ? "Security Command Center"
                      : heroView === "ci"
                        ? "Autonomous CI Monitor"
                        : heroView === "integrations"
                          ? "Integrations & Credentials"
                          : "Find vulnerabilities in the repo."}
                  </span>
                </div>

                {/* Connected Repo Pill */}
                <div className="flex items-center gap-2 shrink-0">
                  <div
                    style={{ borderColor: themeColor.borderTint }}
                    className="flex items-center gap-1.5 rounded-lg bg-[#18191D] border px-2.5 py-1 text-[11px] text-[#D1D5DB]"
                  >
                    <FolderGit2 className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                    <span>8ernity/CycloNet</span>
                  </div>
                  <RotateCw className="w-3.5 h-3.5 text-[#8E929B] hover:text-white cursor-pointer" />
                </div>
              </div>

              {heroView === "security" ? (
                <SecurityCommandCenterView themeColor={themeColor} />
              ) : heroView === "ci" ? (
                <AutonomousCiMonitorView themeColor={themeColor} />
              ) : heroView === "integrations" ? (
                <IntegrationsCredentialsView themeColor={themeColor} />
              ) : (
                <>

              {/* Conversation & Approval Stream */}
              <div className="flex-1 px-5 sm:px-6 py-4 space-y-4 overflow-hidden">
                {/* Right-aligned User Prompt Bubble */}
                <div className="flex justify-end">
                  <div className="rounded-2xl bg-[#222429] border border-[#2F3239] px-4 py-2.5 text-xs text-[#EDEDED] max-w-[460px] leading-relaxed">
                    Fix the application code or dependency vulnerabilities (without editing{" "}
                    <span className="font-mono">.github/workflows/</span>) and create a Draft PR.
                  </div>
                </div>

                {/* ORION Response + Tool Activity */}
                <div className="flex items-start gap-2.5">
                  <div className="h-6 w-6 rounded-full bg-[#181A1E] border border-[#2B2E35] flex items-center justify-center shrink-0 mt-0.5">
                    <Image
                      src="/logo.png"
                      alt="ORION"
                      width={14}
                      height={14}
                      className="h-3.5 w-3.5 object-contain"
                    />
                  </div>
                  <div className="flex-1 min-w-0 space-y-2.5">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="font-semibold text-white">ORION</span>
                      <span className="text-[11px] text-[#6B707B]">07:54</span>
                    </div>

                    {/* Collapsible Worked for Xs header */}
                    <div className="space-y-1 text-xs">
                      <button
                        type="button"
                        onClick={() => setHeroWorkedOpen(!heroWorkedOpen)}
                        className="flex items-center gap-1 text-[#D1D5DB] hover:text-white transition cursor-pointer"
                      >
                        <span>Worked for 38s</span>
                        <ChevronRight
                          style={{ color: themeColor.hex }}
                          className={`w-3.5 h-3.5 transition-transform ${
                            heroWorkedOpen ? "rotate-90" : ""
                          }`}
                        />
                      </button>
                      <div className="flex items-center gap-1.5 text-[11.5px] text-[#8E929B]">
                        <Terminal className="w-3.5 h-3.5 shrink-0" style={{ color: themeColor.hex }} />
                        <span>Scanned 294 files · Read 4 files · Prepared Draft PR</span>
                      </div>
                      {heroWorkedOpen && (
                        <div className="mt-1.5 rounded-lg border border-[#24262C] bg-[#141519] px-3 py-2 font-mono text-[11px] text-[#9CA0A8] space-y-0.5">
                          <div>1. security_scan (npm-audit + static rules) → 294 files</div>
                          <div>2. read_file → frontend/package.json</div>
                          <div>3. write_file → frontend/package.json overrides updated</div>
                          <div>4. prepare_draft_pr → orion/chat-fix-fd72935b</div>
                        </div>
                      )}
                    </div>

                    {/* Concise Agent Summary */}
                    <p className="text-xs sm:text-[13px] text-[#D7D9DF] leading-relaxed">
                      I resolved the high and critical dependency vulnerabilities in{" "}
                      <code
                        style={{ backgroundColor: themeColor.bgTint, borderColor: themeColor.borderTint, color: themeColor.hex }}
                        className="px-1.5 py-0.5 rounded border font-mono text-[11px]"
                      >
                        frontend
                      </code>{" "}
                      by updating{" "}
                      <code
                        style={{ backgroundColor: themeColor.bgTint, borderColor: themeColor.borderTint, color: themeColor.hex }}
                        className="px-1.5 py-0.5 rounded border font-mono text-[11px]"
                      >
                        overrides
                      </code>{" "}
                      for{" "}
                      <code
                        style={{ backgroundColor: themeColor.bgTint, borderColor: themeColor.borderTint, color: themeColor.hex }}
                        className="px-1.5 py-0.5 rounded border font-mono text-[11px]"
                      >
                        minimatch
                      </code>
                      ,{" "}
                      <code
                        style={{ backgroundColor: themeColor.bgTint, borderColor: themeColor.borderTint, color: themeColor.hex }}
                        className="px-1.5 py-0.5 rounded border font-mono text-[11px]"
                      >
                        cross-spawn
                      </code>
                      , and{" "}
                      <code
                        style={{ backgroundColor: themeColor.bgTint, borderColor: themeColor.borderTint, color: themeColor.hex }}
                        className="px-1.5 py-0.5 rounded border font-mono text-[11px]"
                      >
                        dompurify
                      </code>{" "}
                      while keeping{" "}
                      <code className="px-1.5 py-0.5 rounded bg-[#1E2025] border border-[#2C2E35] font-mono text-[11px] text-[#EDEDED]">
                        .github/workflows/
                      </code>{" "}
                      untouched.
                    </p>

                    {/* Draft PR Approval Card (Signature ORION Card from Dash.png) */}
                    <div
                      style={{ borderColor: themeColor.borderTint }}
                      className="rounded-2xl border bg-[#141619] p-4 space-y-2.5 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <GitPullRequest
                            className="w-4 h-4 shrink-0"
                            style={{ color: themeColor.hex }}
                          />
                          <span className="text-[13px] font-semibold text-white truncate">
                            Security &amp; dependency fixes for 8ernity/CycloNet
                          </span>
                        </div>
                        <span
                          style={
                            heroPrStatus === "pending"
                              ? {
                                  backgroundColor: themeColor.bgTint,
                                  borderColor: themeColor.borderTint,
                                  color: themeColor.hex,
                                }
                              : undefined
                          }
                          className={`shrink-0 rounded-full px-2.5 py-0.5 text-[10.5px] font-medium border ${
                            heroPrStatus === "approved"
                              ? "bg-[#14291A] text-[#6EE787] border-[#254D30]"
                              : heroPrStatus === "rejected"
                                ? "bg-[#2A1618] text-[#F87171] border-[#4A2226]"
                                : ""
                          }`}
                        >
                          {heroPrStatus === "approved"
                            ? "Draft PR #5 Opened"
                            : heroPrStatus === "rejected"
                              ? "Rejected"
                              : "Awaiting Approval"}
                        </span>
                      </div>

                      <div className="font-mono text-[11px] text-[#8E929B] truncate">
                        8ernity/CycloNet • orion/chat-fix-fd72935b → main
                      </div>

                      <div>
                        <span className="inline-flex items-center gap-1.5 rounded-md bg-[#1D1F24] border border-[#2C2F36] px-2 py-0.5 font-mono text-[11px] text-[#D1D5DB]">
                          <span className="font-semibold" style={{ color: themeColor.hex }}>M</span>
                          <span>frontend/package.json</span>
                        </span>
                      </div>

                      <button
                        type="button"
                        onClick={() => setHeroDiffOpen(!heroDiffOpen)}
                        className="flex items-center gap-1 text-[11.5px] text-[#8E929B] hover:text-white transition cursor-pointer"
                      >
                        <ChevronRight
                          className={`w-3.5 h-3.5 transition-transform ${
                            heroDiffOpen ? "rotate-90" : ""
                          }`}
                        />
                        <span>{heroDiffOpen ? "Hide diff preview" : "Show diff preview"}</span>
                      </button>

                      {heroDiffOpen && (
                        <div className="rounded-lg border border-[#25282E] bg-[#0D0F12] p-2.5 font-mono text-[11px] leading-relaxed overflow-x-auto">
                          <div className="text-[#8E929B]">@@ -4,7 +4,9 @@</div>
                          <div className="text-[#EF4444] bg-[#EF4444]/10 px-1.5">
                            - &quot;minimatch&quot;: &quot;11.0.5&quot;
                          </div>
                          <div className="text-[#4ADE80] bg-[#4ADE80]/10 px-1.5">
                            + &quot;minimatch&quot;: &quot;11.0.8&quot;,
                          </div>
                          <div className="text-[#4ADE80] bg-[#4ADE80]/10 px-1.5">
                            + &quot;cross-spawn&quot;: &quot;7.0.6&quot;,
                          </div>
                          <div className="text-[#4ADE80] bg-[#4ADE80]/10 px-1.5">
                            + &quot;dompurify&quot;: &quot;3.2.4&quot;
                          </div>
                        </div>
                      )}

                      <div className="flex items-center gap-2 pt-0.5">
                        <button
                          type="button"
                          onClick={() => setHeroPrStatus("approved")}
                          style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
                          className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition hover:opacity-90 active:scale-[0.98] cursor-pointer"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>Approve &amp; Open Draft PR</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setHeroPrStatus("rejected")}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-[#1A1C20] hover:bg-[#23262C] border border-[#2D3038] px-3 py-1.5 text-xs font-medium text-[#D1D5DB] transition cursor-pointer"
                        >
                          <XCircle className="w-3.5 h-3.5 text-[#9CA0A8]" />
                          <span>Reject</span>
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Bottom Composer + Disclaimer */}
              <div className="px-5 sm:px-6 pb-3 pt-1 space-y-1.5">
                <div
                  style={{ borderColor: themeColor.borderTint }}
                  className="rounded-2xl border bg-[#1E2025] px-4 py-2.5 space-y-2 transition-colors"
                >
                  <input
                    type="text"
                    readOnly
                    placeholder="Ask ORION anything about your workspace or repositories..."
                    className="w-full bg-transparent text-xs text-[#E5E7EB] placeholder-[#7B808C] outline-none"
                  />
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <Plus className="w-4 h-4 text-[#8E929B] hover:text-white cursor-pointer" />
                      <div className="flex items-center gap-1.5 rounded-lg bg-[#272A31] border border-[#343841] px-2.5 py-1 text-[11px] text-[#E5E7EB]">
                        <FolderGit2 className="w-3.5 h-3.5" style={{ color: themeColor.hex }} />
                        <span>8ernity/CycloNet</span>
                        <ChevronDown className="w-3 h-3 text-[#8E929B]" />
                      </div>
                    </div>
                    <div className="flex items-center gap-2.5">
                      <div className="flex items-center gap-1 text-[11px] text-[#9CA0A8] cursor-pointer hover:text-white">
                        <span>gemini-3.8-flash</span>
                        <ChevronDown className="w-3 h-3" />
                      </div>
                      <Mic className="w-3.5 h-3.5 text-[#8E929B] hover:text-white cursor-pointer" />
                      <Link
                        href={APP_URL}
                        className="w-7 h-7 rounded-full flex items-center justify-center transition hover:opacity-90"
                        style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
                        title="Launch app"
                      >
                        <ArrowUp className="w-3.5 h-3.5 stroke-[2.25]" />
                      </Link>
                    </div>
                  </div>
                </div>
                <p className="text-center text-[10.5px] text-[#6B707B]">
                  ORION may produce bugs or unintended patches. Verify code changes before merging.
                </p>
              </div>
                </>
              )}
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
            {/* Feature 1: Security Command Center (Recreated from D:\Downloads\Secure.png) */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Live JSX Security Command Center Mockup */}
              <div
                className="relative h-[370px] sm:h-[395px] w-full max-w-[520px] mx-auto rounded-[24px] overflow-hidden bg-[#0F0F11] border border-white/[0.14] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] flex flex-col order-1 lg:order-1"
                style={{ isolation: "isolate" }}
              >
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background: `radial-gradient(ellipse 75% 65% at 85% 100%, ${themeColor.bgTint}, transparent 72%)`,
                  }}
                />
                <SecurityCommandCenterView themeColor={themeColor} compact />
              </div>

              {/* Right: Copy description */}
              <div className="flex flex-col justify-center order-2 lg:order-2">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Security Command Center
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[40ch]">
                  Continuous event-driven SAST, SCA dependency audits, and secret defense across every commit — with one-click Draft PR remediation.
                </p>
              </div>
            </article>

            {/* Feature 2: Autonomous CI Monitor (Recreated from D:\Downloads\CI.png) */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Copy */}
              <div className="flex flex-col justify-center order-2 lg:order-1">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Autonomous CI Monitor
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[40ch]">
                  Ingest exact-commit GitHub Actions failures, reproduce them inside an isolated sandbox, and generate verified repair Draft PRs under repo guardrails.
                </p>
              </div>

              {/* Right: Live JSX Autonomous CI Monitor Mockup */}
              <div
                className="relative h-[370px] sm:h-[395px] w-full max-w-[520px] mx-auto rounded-[24px] overflow-hidden bg-[#0F0F11] border border-white/[0.14] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] flex flex-col order-1 lg:order-2"
                style={{ isolation: "isolate" }}
              >
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background: `radial-gradient(ellipse 75% 65% at 85% 100%, ${themeColor.bgTint}, transparent 72%)`,
                  }}
                />
                <AutonomousCiMonitorView themeColor={themeColor} compact />
              </div>
            </article>

            {/* Feature 3: Integrations & Credentials (Recreated from D:\Downloads\Integ.png) */}
            <article className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16 items-center">
              {/* Left: Live JSX Integrations & Credentials Mockup */}
              <div
                className="relative h-[370px] sm:h-[395px] w-full max-w-[520px] mx-auto rounded-[24px] overflow-hidden bg-[#0F0F11] border border-white/[0.14] shadow-[0_20px_60px_-15px_rgba(0,0,0,0.85)] flex flex-col order-1 lg:order-1"
                style={{ isolation: "isolate" }}
              >
                <div
                  className="absolute inset-0 pointer-events-none -z-10 opacity-70"
                  style={{
                    background: `radial-gradient(ellipse 75% 65% at 85% 100%, ${themeColor.bgTint}, transparent 72%)`,
                  }}
                />
                <IntegrationsCredentialsView themeColor={themeColor} compact />
              </div>

              {/* Right: Copy */}
              <div className="flex flex-col justify-center order-2 lg:order-2">
                <h3 className="text-[clamp(22px,2.1vw,28px)] font-medium tracking-[-0.03em] text-[#EBECEA] leading-[1.2] text-balance">
                  Integrations &amp; Credentials
                </h3>
                <p className="text-[15px] leading-[1.6] text-[#ACAFAB] mt-3 max-w-[40ch]">
                  Bring your own API keys for Google Gemini, OpenRouter, DeepSeek, Mistral, Cohere, and Azure OpenAI with live model discovery and key testing.
                </p>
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
                href={WINDOWS_DOWNLOAD_URL}
                style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
                className="font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition hover:opacity-90"
              >
                <span>Download for Windows</span>
                <MicrosoftLogo className="w-3.5 h-3.5" />
              </a>
              <a
                href={WEB_APP_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="text-xs text-[#888d96] hover:text-white flex items-center gap-1 transition mt-1"
              >
                <span>Use in web</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          </div>

          {/* Card 2: Mobile */}
          <div className="rounded-2xl bg-[#111316] border border-[#23262c] p-8 flex flex-col justify-between hover:border-[#383d44] transition">
            <div className="space-y-1">
              <h4 className="text-2xl font-bold text-white">Mobile</h4>
              <p className="text-sm text-[#888d96]">iOS and Android</p>
            </div>
            <div className="pt-8 flex items-start">
              <span
                style={{
                  backgroundColor: themeColor.bgTint,
                  borderColor: themeColor.borderTint,
                  color: themeColor.hex,
                }}
                className="inline-flex items-center gap-2 rounded-xl border px-5 py-2.5 text-sm font-semibold"
              >
                <Smartphone className="w-4 h-4" />
                <span>Coming soon</span>
              </span>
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
                style={{ backgroundColor: themeColor.hex, color: themeColor.onAccentHex }}
                className="font-semibold px-5 py-2.5 rounded-xl text-sm flex items-center gap-2 transition group shadow-sm active:scale-95 hover:opacity-90"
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
