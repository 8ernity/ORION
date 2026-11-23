"use client";

import React from "react";

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  leftExtra?: React.ReactNode;
  center?: React.ReactNode;
  actions?: React.ReactNode;
  borderless?: boolean;
}

export function PageHeader({
  title,
  subtitle,
  leftExtra,
  center,
  actions,
  borderless = false,
}: PageHeaderProps) {
  return (
    <header
      className={`flex h-[50px] shrink-0 items-center justify-between gap-4 px-5 ${
        borderless ? "" : "border-b"
      }`}
      style={{
        backgroundColor: borderless ? "transparent" : "var(--orion-bg)",
        borderColor: "var(--orion-border)",
        color: "var(--orion-text)",
      }}
    >
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-[14.5px] font-semibold tracking-tight leading-snug" style={{ color: "var(--orion-text)" }}>
            {title}
          </h1>
          {subtitle && (
            <p className="truncate text-[11.5px] leading-tight" style={{ color: "var(--orion-text-secondary)" }}>
              {subtitle}
            </p>
          )}
        </div>
        {leftExtra}
      </div>

      {center && <div className="flex shrink-0 items-center justify-center">{center}</div>}

      <div className="flex min-w-0 flex-1 items-center justify-end gap-2">{actions}</div>
    </header>
  );
}
