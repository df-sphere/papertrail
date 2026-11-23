import React from "react";
import { Maximize2, Minimize2 } from "lucide-react";

export function EvidencePreview({
  id,
  title,
  expanded,
  toggle,
  children,
  footer,
  className = "",
}: {
  id: string;
  title: string;
  expanded: boolean;
  toggle: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
}) {
  return (
    <figure
      className={`evidence-preview ${expanded ? "expanded" : "compact"} ${className}`}
      data-evidence-id={id}
    >
      <div className="section-heading">
        <h5>{title}</h5>
        <button
          type="button"
          aria-label={`${expanded ? "Collapse" : "Expand"} ${title}`}
          aria-expanded={expanded}
          onClick={toggle}
        >
          {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          {expanded ? "Collapse" : "Expand"}
        </button>
      </div>
      <div className="evidence-preview-content">
        {children}
        {!expanded && (
          <button
            type="button"
            className="preview-hit-target"
            aria-label={`Expand preview: ${title}`}
            onClick={toggle}
          >
            <span className="sr-only">Expand {title}</span>
          </button>
        )}
      </div>
      {footer}
    </figure>
  );
}
