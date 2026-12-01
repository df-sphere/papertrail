import { useMemo, useRef, useState, type RefObject } from "react";
import { textMatches, textRange } from "./textSearch";

// Only explicit navigation scrolls the editor. PDF following never calls this.
export function revealSource(
  input: HTMLTextAreaElement,
  start: number,
  end: number,
) {
  const mirror =
    input.parentElement!.querySelector<HTMLElement>(".source-mirror")!;
  input.focus({ preventScroll: true });
  input.setSelectionRange(start, end);
  input.scrollTop = 0;
  const bounds = textRange(
    mirror,
    start,
    Math.max(start + 1, end),
  )?.getBoundingClientRect();
  if (!bounds) return;
  let parent = input.parentElement;
  while (parent) {
    if (
      /(auto|scroll)/.test(getComputedStyle(parent).overflowY) &&
      parent.scrollHeight > parent.clientHeight
    ) {
      const box = parent.getBoundingClientRect();
      const header =
        parent.querySelector(".paper-editor-header")?.getBoundingClientRect()
          .height || 0;
      const top = box.top + header + 60,
        bottom = Math.min(box.bottom, innerHeight) - 35;
      parent.scrollTop += bounds.top - (top + bottom) / 2;
      break;
    }
    parent = parent.parentElement;
  }
}

export function SourceEditor({
  value,
  onChange,
  inputRef,
  onSelection,
  disabled = false,
  latex = true,
  label = "Manuscript text",
  className = "manuscript-input",
  required = false,
}: {
  value: string;
  onChange: (value: string) => void;
  inputRef: RefObject<HTMLTextAreaElement | null>;
  onSelection?: (input: HTMLTextAreaElement) => void;
  disabled?: boolean;
  latex?: boolean;
  label?: string;
  className?: string;
  required?: boolean;
}) {
  const [query, setQuery] = useState(""),
    [active, setActive] = useState(0);
  const find = useRef<HTMLInputElement>(null);
  const matches = useMemo(() => textMatches(value, query), [value, query]);
  const index = Math.min(active, Math.max(0, matches.length - 1));
  function navigate(next: number) {
    if (!matches.length || !inputRef.current) return;
    next = (next + matches.length) % matches.length;
    setActive(next);
    revealSource(inputRef.current, matches[next].start, matches[next].end);
    onSelection?.(inputRef.current);
  }
  const parts = [];
  let offset = 0;
  for (const [n, match] of matches.entries()) {
    parts.push(value.slice(offset, match.start));
    parts.push(
      <mark key={match.start} className={n === index ? "current" : ""}>
        {value.slice(match.start, match.end)}
      </mark>,
    );
    offset = match.end;
  }
  parts.push(value.slice(offset) + "\n");
  const styles = className + (latex ? " latex-input" : "");
  return (
    <div className="source-editor">
      <div
        className="source-search"
        role="search"
        aria-label="Source text search"
      >
        <input
          ref={find}
          aria-label="Find in source"
          placeholder="Find in source (Ctrl/Cmd+F)"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              navigate(index);
            }
          }}
        />
        <button
          type="button"
          disabled={!matches.length}
          onClick={() => navigate(index)}
        >
          Find in source
        </button>
        <button
          type="button"
          aria-label="Previous source match"
          disabled={!matches.length}
          onClick={() => navigate(index - 1)}
        >
          ‹
        </button>
        <button
          type="button"
          aria-label="Next source match"
          disabled={!matches.length}
          onClick={() => navigate(index + 1)}
        >
          ›
        </button>
        {query && (
          <button
            type="button"
            onClick={() => {
              setQuery("");
              find.current?.focus();
            }}
          >
            Clear
          </button>
        )}
        <small role="status">
          {query.trim()
            ? matches.length
              ? `${index + 1} of ${matches.length}`
              : "No source matches"
            : ""}
        </small>
      </div>
      <div className="source-surface">
        <pre aria-hidden="true" className={`${styles} source-mirror`}>
          {parts}
        </pre>
        <textarea
          ref={inputRef}
          className={`${styles} source-input`}
          aria-label={label}
          value={value}
          required={required}
          disabled={disabled}
          spellCheck={!latex}
          maxLength={100000}
          placeholder={
            latex
              ? "Paste your LaTeX document here…"
              : "Write your manuscript here…"
          }
          onChange={(e) => {
            onChange(e.target.value);
            onSelection?.(e.currentTarget);
          }}
          onSelect={(e) => onSelection?.(e.currentTarget)}
          onClick={(e) => onSelection?.(e.currentTarget)}
          onKeyUp={(e) => onSelection?.(e.currentTarget)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
              e.preventDefault();
              find.current?.focus();
              find.current?.select();
            }
          }}
        />
      </div>
    </div>
  );
}
