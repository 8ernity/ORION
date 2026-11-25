"use client";

import React from "react";

export function SettingsSection({
  title,
  description,
  children,
}: {
  title?: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="py-5 first:pt-2">
      {(title || description) && (
        <div className="mb-3">
          {title && (
            <h2
              className="text-[15px] font-semibold tracking-tight"
              style={{ color: "var(--orion-text)" }}
            >
              {title}
            </h2>
          )}
          {description && (
            <p
              className="mt-0.5 text-[12.5px] leading-relaxed"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              {description}
            </p>
          )}
        </div>
      )}
      <div
        className="divide-y"
        style={{ borderColor: "var(--orion-border)" }}
      >
        {children}
      </div>
    </section>
  );
}

export function SettingsRow({
  id,
  label,
  description,
  children,
  highlighted = false,
  vertical = false,
}: {
  id?: string;
  label: string;
  description?: string;
  children: React.ReactNode;
  highlighted?: boolean;
  vertical?: boolean;
}) {
  return (
    <div
      id={id ? `setting-${id}` : undefined}
      className={`flex ${
        vertical ? "flex-col gap-3" : "flex-col sm:flex-row sm:items-center sm:justify-between gap-3 sm:gap-6"
      } py-3.5 transition-colors rounded-md ${
        highlighted ? "px-2 -mx-2 ring-1" : ""
      }`}
      style={{
        borderColor: "var(--orion-border)",
        backgroundColor: highlighted ? "var(--orion-surface)" : undefined,
        boxShadow: highlighted ? "0 0 0 1px var(--orion-accent)" : undefined,
      }}
    >
      <div className="min-w-0 flex-1">
        <div
          className="text-[13.5px] font-medium leading-snug"
          style={{ color: "var(--orion-text)" }}
        >
          {label}
        </div>
        {description && (
          <p
            className="mt-0.5 text-[12.5px] leading-relaxed"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            {description}
          </p>
        )}
      </div>
      <div className={vertical ? "w-full" : "shrink-0 flex items-center justify-end gap-2"}>
        {children}
      </div>
    </div>
  );
}

export function SettingsSwitch({
  checked,
  onChange,
  disabled = false,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 ${
        disabled ? "opacity-45 cursor-not-allowed" : "cursor-pointer"
      }`}
      style={{
        backgroundColor: checked ? "var(--orion-accent)" : "var(--orion-surface-selected)",
        border: "1px solid var(--orion-border)",
      }}
    >
      <span
        className={`inline-block h-3.5 w-3.5 rounded-full transition-transform ${
          checked ? "translate-x-4" : "translate-x-0.5"
        }`}
        style={{
          backgroundColor: checked ? "var(--orion-accent-foreground)" : "var(--orion-text)",
        }}
      />
    </button>
  );
}

export function SettingsSelect({
  value,
  onChange,
  options,
  disabled = false,
  ariaLabel,
}: {
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  disabled?: boolean;
  ariaLabel?: string;
}) {
  return (
    <select
      aria-label={ariaLabel}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      className="min-w-[170px] max-w-[260px] rounded-lg px-3 py-1.5 text-[13px] focus:outline-none focus-visible:ring-2 cursor-pointer disabled:opacity-50"
      style={{
        backgroundColor: "var(--orion-input)",
        color: "var(--orion-text)",
        border: "1px solid var(--orion-border)",
      }}
    >
      {options.map((opt) => (
        <option
          key={opt.value}
          value={opt.value}
          style={{
            backgroundColor: "var(--orion-surface)",
            color: "var(--orion-text)",
          }}
        >
          {opt.label}
        </option>
      ))}
    </select>
  );
}

export function SettingsColorPicker({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (hex: string) => void;
  label: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <input
        type="color"
        aria-label={label}
        value={/^#[0-9A-Fa-f]{6}$/.test(value) ? value : "#10A37F"}
        onChange={(e) => onChange(e.target.value)}
        className="h-7 w-9 rounded cursor-pointer bg-transparent border-0 p-0"
      />
      <input
        type="text"
        aria-label={`${label} hex`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-24 rounded-lg px-2.5 py-1 text-xs font-mono focus:outline-none"
        style={{
          backgroundColor: "var(--orion-input)",
          color: "var(--orion-text)",
          border: "1px solid var(--orion-border)",
        }}
      />
    </div>
  );
}

export function SettingsConfirmDialog({
  isOpen,
  title,
  message,
  confirmLabel = "Confirm",
  destructive = true,
  requireText,
  onCancel,
  onConfirm,
}: {
  isOpen: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  destructive?: boolean;
  requireText?: string;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const [typed, setTyped] = React.useState("");

  if (!isOpen) return null;
  const canConfirm = !requireText || typed.trim() === requireText;

  const handleCancel = () => {
    setTyped("");
    onCancel();
  };

  const handleConfirm = () => {
    setTyped("");
    onConfirm();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-xs p-4">
      <div
        role="dialog"
        aria-modal="true"
        className="w-full max-w-md rounded-xl p-5 shadow-2xl space-y-4"
        style={{
          backgroundColor: "var(--orion-surface)",
          color: "var(--orion-text)",
          border: "1px solid var(--orion-border)",
        }}
      >
        <h3 className="text-[15px] font-semibold">{title}</h3>
        <p className="text-[13px] leading-relaxed" style={{ color: "var(--orion-text-secondary)" }}>
          {message}
        </p>
        {requireText && (
          <div>
            <div className="text-xs mb-1.5" style={{ color: "var(--orion-text-secondary)" }}>
              Type <code className="font-mono font-semibold">{requireText}</code> to confirm:
            </div>
            <input
              type="text"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              className="w-full rounded-lg px-3 py-2 text-xs font-mono focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
          </div>
        )}
        <div className="flex items-center justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={handleCancel}
            className="rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: "var(--orion-surface-hover)",
              color: "var(--orion-text)",
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!canConfirm}
            onClick={handleConfirm}
            className="rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: destructive ? "#D96B6B" : "var(--orion-accent)",
              color: destructive ? "#FFFFFF" : "var(--orion-accent-foreground)",
            }}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
