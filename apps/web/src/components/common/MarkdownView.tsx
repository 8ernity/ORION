"use client";

import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy } from "lucide-react";

interface MarkdownViewProps {
  content: string;
  className?: string;
}

function extractText(node: React.ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (React.isValidElement<{ children?: React.ReactNode }>(node)) {
    return extractText(node.props.children);
  }
  return "";
}

function CodeBlock({
  className,
  children,
}: {
  className?: string;
  children?: React.ReactNode;
}) {
  const [copied, setCopied] = useState(false);
  const lang = className?.replace("language-", "").trim() || "";
  const rawCode = extractText(children).replace(/\n$/, "");

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(rawCode);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable
    }
  };

  return (
    <div
      className="relative my-3.5 rounded-xl overflow-hidden border"
      style={{
        borderColor: "var(--orion-border)",
        backgroundColor: "var(--orion-rail)",
      }}
    >
      <div
        className="flex items-center justify-between px-3.5 py-1.5 border-b text-[11px]"
        style={{
          borderColor: "var(--orion-border)",
          backgroundColor: "var(--orion-surface)",
          color: "var(--orion-text-secondary)",
        }}
      >
        <span className="font-mono">{lang || "code"}</span>
        <button
          type="button"
          onClick={handleCopy}
          aria-label="Copy code"
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] transition cursor-pointer hover:opacity-90"
          style={{ color: "var(--orion-text-secondary)" }}
        >
          {copied ? <Check className="h-3 w-3 text-[#4CAF74]" /> : <Copy className="h-3 w-3" />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre
        className="p-3.5 text-[12.5px] font-mono overflow-x-auto leading-[1.55] select-text"
        style={{ color: "var(--orion-text)" }}
      >
        <code className={className}>{children}</code>
      </pre>
    </div>
  );
}

export function MarkdownView({ content, className = "" }: MarkdownViewProps) {
  return (
    <div
      className={`markdown-body text-[14.5px] leading-[1.6] break-words select-text ${className}`}
      style={{ color: "var(--orion-text)" }}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1
              className="text-[19px] font-semibold mt-5 mb-2.5 pb-1.5 border-b tracking-tight"
              style={{ color: "var(--orion-text)", borderColor: "var(--orion-border)" }}
            >
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-[16px] font-semibold mt-4 mb-2 tracking-tight" style={{ color: "var(--orion-text)" }}>
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-[14.5px] font-semibold mt-3.5 mb-1.5" style={{ color: "var(--orion-text)" }}>
              {children}
            </h3>
          ),
          h4: ({ children }) => (
            <h4 className="text-[13px] font-semibold mt-2.5 mb-1" style={{ color: "var(--orion-text)" }}>
              {children}
            </h4>
          ),
          p: ({ children }) => <p className="mb-3 last:mb-0 leading-[1.6]">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold" style={{ color: "var(--orion-text)" }}>
              {children}
            </strong>
          ),
          em: ({ children }) => <em className="italic opacity-90">{children}</em>,
          ul: ({ children }) => (
            <ul className="list-disc list-outside ml-5 space-y-1.5 mb-3">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal list-outside ml-5 space-y-1.5 mb-3">{children}</ol>
          ),
          li: ({ children }) => (
            <li className="leading-[1.6] pl-1 [&>p]:inline [&>p]:mb-0 [&>p]:leading-[1.6]">
              {children}
            </li>
          ),
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          code: ({ className, children, ...props }: { className?: string; children?: React.ReactNode; [key: string]: any }) => {
            const isCodeBlock = Boolean(className && className.includes("language-"));
            if (!isCodeBlock) {
              return (
                <code
                  className="rounded px-1.5 py-0.5 font-mono text-[12.5px] border"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text)",
                  }}
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return <CodeBlock className={className}>{children}</CodeBlock>;
          },
          table: ({ children }) => (
            <div
              className="my-3.5 overflow-x-auto rounded-xl border"
              style={{ borderColor: "var(--orion-border)" }}
            >
              <table className="w-full text-left text-[13px] border-collapse">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead
              className="border-b"
              style={{
                backgroundColor: "var(--orion-surface)",
                color: "var(--orion-text)",
                borderColor: "var(--orion-border)",
              }}
            >
              {children}
            </thead>
          ),
          tbody: ({ children }) => <tbody>{children}</tbody>,
          tr: ({ children }) => (
            <tr className="border-b last:border-b-0" style={{ borderColor: "var(--orion-border)" }}>
              {children}
            </tr>
          ),
          th: ({ children }) => (
            <th className="px-3 py-2 font-semibold" style={{ color: "var(--orion-text)" }}>
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-3 py-2" style={{ color: "var(--orion-text-secondary)" }}>
              {children}
            </td>
          ),
          blockquote: ({ children }) => (
            <blockquote
              className="my-3 border-l-2 pl-3.5 italic"
              style={{ borderColor: "var(--orion-accent)", color: "var(--orion-text-secondary)" }}
            >
              {children}
            </blockquote>
          ),
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2 hover:opacity-80"
              style={{ color: "var(--orion-accent)" }}
            >
              {children}
            </a>
          ),
          hr: () => <hr className="my-4" style={{ borderColor: "var(--orion-border)" }} />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
