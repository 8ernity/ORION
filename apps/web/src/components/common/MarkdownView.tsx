"use client";

import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface MarkdownViewProps {
  content: string;
  className?: string;
}

export function MarkdownView({ content, className = "" }: MarkdownViewProps) {
  return (
    <div className={`markdown-body text-[#ECECEC] text-[14px] leading-relaxed break-words ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="text-xl font-bold text-[#F5F5F5] mt-4 mb-2 pb-1 border-b border-[#333333]">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-base font-semibold text-[#F5F5F5] mt-3.5 mb-2">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-sm font-semibold text-[#E5E5E5] mt-3 mb-1.5">
              {children}
            </h3>
          ),
          h4: ({ children }) => (
            <h4 className="text-xs font-semibold text-[#E5E5E5] mt-2 mb-1">
              {children}
            </h4>
          ),
          p: ({ children }) => <p className="mb-2.5 last:mb-0 leading-relaxed">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold text-[#FFFFFF]">{children}</strong>
          ),
          em: ({ children }) => <em className="italic text-[#E0E0E0]">{children}</em>,
          ul: ({ children }) => (
            <ul className="list-disc list-outside ml-5 space-y-1.5 mb-3 text-[#ECECEC]">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal list-outside ml-5 space-y-1.5 mb-3 text-[#ECECEC]">{children}</ol>
          ),
          li: ({ children }) => (
            <li className="leading-relaxed pl-1 text-[#ECECEC] [&>p]:inline [&>p]:mb-0 [&>p]:leading-relaxed">{children}</li>
          ),
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          code: ({ className, children, ...props }: { className?: string; children?: React.ReactNode; [key: string]: any }) => {
            const isCodeBlock = className && className.includes("language-");
            if (!isCodeBlock) {
              return (
                <code
                  className="rounded bg-[#282828] px-1.5 py-0.5 font-mono text-[12px] text-[#E0B566] border border-[#3A3A3A]"
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <div className="relative my-3 rounded-lg overflow-hidden border border-[#333333] bg-[#1A1A1A]">
                <pre className="p-3 text-[12px] font-mono overflow-x-auto text-[#E6E6E6] leading-normal">
                  <code className={className} {...props}>
                    {children}
                  </code>
                </pre>
              </div>
            );
          },
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-lg border border-[#333333]">
              <table className="w-full text-left text-xs border-collapse">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-[#242424] text-[#F5F5F5] border-b border-[#333333]">
              {children}
            </thead>
          ),
          tbody: ({ children }) => <tbody className="divide-y divide-[#2A2A2A]">{children}</tbody>,
          tr: ({ children }) => <tr className="hover:bg-[#202020] transition-colors">{children}</tr>,
          th: ({ children }) => (
            <th className="px-3 py-2 font-semibold text-[#FFFFFF]">{children}</th>
          ),
          td: ({ children }) => <td className="px-3 py-2 text-[#CFCFCF]">{children}</td>,
          blockquote: ({ children }) => (
            <blockquote className="my-2 border-l-2 border-[#10A37F] pl-3 italic text-[#A0A0A0]">
              {children}
            </blockquote>
          ),
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="text-[#58A6FF] hover:underline"
            >
              {children}
            </a>
          ),
          hr: () => <hr className="my-3 border-[#333333]" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
