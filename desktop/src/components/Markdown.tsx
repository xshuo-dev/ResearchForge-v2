import { useMemo } from "react";

import type { RfEvent } from "../lib/types";

/** Minimal, dependency-free Markdown renderer for report.md previews. */
export default function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => parse(text), [text]);
  return <div className="markdown">{blocks}</div>;
}

function inline(text: string, keyPrefix: string) {
  const nodes: React.ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("**")) {
      nodes.push(<strong key={`${keyPrefix}-b-${index}`}>{token.slice(2, -2)}</strong>);
    } else {
      nodes.push(
        <code key={`${keyPrefix}-c-${index}`} className="inline-code">
          {token.slice(1, -1)}
        </code>,
      );
    }
    last = match.index + token.length;
    index += 1;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function parse(text: string): React.ReactNode[] {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const out: React.ReactNode[] = [];
  let index = 0;
  let key = 0;

  while (index < lines.length) {
    const line = lines[index];

    if (line.trim() === "") {
      index += 1;
      continue;
    }

    if (line.startsWith("```")) {
      const fenceKey = `code-${key++}`;
      const language = line.slice(3).trim();
      const body: string[] = [];
      index += 1;
      while (index < lines.length && !lines[index].startsWith("```")) {
        body.push(lines[index]);
        index += 1;
      }
      index += 1;
      out.push(
        <pre key={fenceKey} className="md-code" data-language={language}>
          <code>{body.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      const Tag = (`h${level + 2}` as unknown) as "h3";
      out.push(
        <Tag key={`h-${key++}`} className={`md-h md-h${level}`}>
          {inline(heading[2], `h-${key}`)}
        </Tag>,
      );
      index += 1;
      continue;
    }

    if (line.trim().startsWith("|")) {
      const tableKey = `table-${key++}`;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trim().startsWith("|")) {
        const raw = lines[index].trim();
        if (!/^\|?[\s:-]+\|[\s:|-]*$/.test(raw)) {
          rows.push(
            raw
              .replace(/^\||\|$/g, "")
              .split("|")
              .map((cell) => cell.trim()),
          );
        }
        index += 1;
      }
      const [head, ...rest] = rows;
      out.push(
        <table key={tableKey} className="md-table">
          {head && (
            <thead>
              <tr>
                {head.map((cell, i) => (
                  <th key={`${tableKey}-th-${i}`}>{inline(cell, `${tableKey}-th-${i}`)}</th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {rest.map((row, r) => (
              <tr key={`${tableKey}-tr-${r}`}>
                {row.map((cell, c) => (
                  <td key={`${tableKey}-td-${r}-${c}`}>{inline(cell, `${tableKey}-td-${r}-${c}`)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>,
      );
      continue;
    }

    if (/^[-*]\s+/.test(line)) {
      const listKey = `ul-${key++}`;
      const items: string[] = [];
      while (index < lines.length && /^[-*]\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^[-*]\s+/, ""));
        index += 1;
      }
      out.push(
        <ul key={listKey} className="md-list">
          {items.map((item, i) => (
            <li key={`${listKey}-${i}`}>{inline(item, `${listKey}-${i}`)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    if (/^\d+\.\s+/.test(line)) {
      const listKey = `ol-${key++}`;
      const items: string[] = [];
      while (index < lines.length && /^\d+\.\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\d+\.\s+/, ""));
        index += 1;
      }
      out.push(
        <ol key={listKey} className="md-list">
          {items.map((item, i) => (
            <li key={`${listKey}-${i}`}>{inline(item, `${listKey}-${i}`)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    const paragraphKey = `p-${key++}`;
    const paragraph: string[] = [];
    while (
      index < lines.length &&
      lines[index].trim() !== "" &&
      !lines[index].startsWith("```") &&
      !/^#{1,4}\s/.test(lines[index]) &&
      !lines[index].trim().startsWith("|") &&
      !/^[-*]\s+/.test(lines[index]) &&
      !/^\d+\.\s+/.test(lines[index])
    ) {
      paragraph.push(lines[index]);
      index += 1;
    }
    out.push(
      <p key={paragraphKey} className="md-p">
        {inline(paragraph.join(" "), paragraphKey)}
      </p>,
    );
  }

  return out;
}

const PYTHON_KEYWORDS =
  /\b(import|from|as|def|return|if|elif|else|for|while|in|not|and|or|is|None|True|False|try|except|finally|with|class|lambda|yield|raise|pass|break|continue|global|assert)\b/g;

/** Tiny highlighter: comments, strings and keywords. No external dependency. */
export function highlightPython(line: string): React.ReactNode {
  const trimmed = line.trimStart();
  if (trimmed.startsWith("#")) {
    return <span className="tok-comment">{line}</span>;
  }
  const parts: React.ReactNode[] = [];
  const pattern = /("[^"]*"|'[^']*'|#[^\n]*)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  const pushCode = (chunk: string, key: string) => {
    const segments = chunk.split(PYTHON_KEYWORDS);
    segments.forEach((segment, si) => {
      if (PYTHON_KEYWORDS.test(segment) && si % 2 === 1) {
        parts.push(
          <span key={`${key}-kw-${si}`} className="tok-key">
            {segment}
          </span>,
        );
      } else {
        parts.push(<span key={`${key}-t-${si}`}>{segment}</span>);
      }
      PYTHON_KEYWORDS.lastIndex = 0;
    });
  };
  while ((match = pattern.exec(line)) !== null) {
    if (match.index > last) pushCode(line.slice(last, match.index), `c-${i}`);
    const token = match[0];
    parts.push(
      <span key={`s-${i}`} className={token.startsWith("#") ? "tok-comment" : "tok-str"}>
        {token}
      </span>,
    );
    last = match.index + token.length;
    i += 1;
  }
  if (last < line.length) pushCode(line.slice(last), "tail");
  return <>{parts}</>;
}

export function eventPayloadPreview(event: RfEvent): string {
  const payload = event.payload ?? {};
  for (const key of ["command", "text", "message", "path", "error", "reason"]) {
    const value = payload[key];
    if (typeof value === "string" && value.trim()) {
      return value.length > 160 ? `${value.slice(0, 160)}…` : value;
    }
  }
  const json = JSON.stringify(payload);
  return json.length > 160 ? `${json.slice(0, 160)}…` : json;
}
