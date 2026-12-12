"use client";

import { parseAnswer } from "@/lib/citations";
import { type Inline, parseMarkdown } from "@/lib/markdown";
import type { Citation } from "@/lib/types";
import { CitationBadge } from "./CitationBadge";

/**
 * Antwort mit Markdown-Grundformen (Absätze, Listen, fett) und klickbaren
 * [n]-Zitaten. Kein innerHTML: Alles wird als React-Elemente gerendert.
 */
export function AnswerText({
  text,
  citations,
  onCitationClick,
  activeCitation,
}: {
  text: string;
  citations: Citation[];
  onCitationClick: (citation: Citation) => void;
  activeCitation: Citation | null;
}) {
  const validNumbers = citations.map((c) => c.n);
  const byNumber = new Map(citations.map((c) => [c.n, c]));

  const renderInline = (parts: Inline[]) =>
    parts.map((part, i) => {
      const content = parseAnswer(part.text, validNumbers).map((segment, j) =>
        segment.kind === "text" ? (
          <span key={j}>{segment.text}</span>
        ) : (
          <CitationBadge
            key={j}
            n={segment.n}
            active={activeCitation?.n === segment.n}
            onClick={() => {
              const citation = byNumber.get(segment.n);
              if (citation) onCitationClick(citation);
            }}
          />
        ),
      );
      return part.bold ? (
        <strong key={i} className="font-semibold">
          {content}
        </strong>
      ) : (
        <span key={i}>{content}</span>
      );
    });

  return (
    <div className="flex flex-col gap-2">
      {parseMarkdown(text).map((block, i) => {
        if (block.kind === "heading") {
          return (
            <p key={i} className="font-semibold">
              {renderInline(block.inline)}
            </p>
          );
        }
        if (block.kind === "list") {
          const ListTag = block.ordered ? "ol" : "ul";
          return (
            <ListTag
              key={i}
              className={`flex flex-col gap-1 pl-5 ${block.ordered ? "list-decimal" : "list-disc"}`}
            >
              {block.items.map((item, j) => (
                <li key={j}>{renderInline(item)}</li>
              ))}
            </ListTag>
          );
        }
        return <p key={i}>{renderInline(block.inline)}</p>;
      })}
    </div>
  );
}
