import { useEffect, useId, useState } from "react";
import { Minus, Plus } from "lucide-react";
import {
  MIN_PDF_ZOOM,
  MAX_PDF_ZOOM,
  parsePdfZoom,
  stepPdfZoom,
} from "./pdfZoom";

export function ZoomControl({
  value,
  change,
  disabled,
  label = "PDF zoom",
}: {
  value: number;
  change: (value: number) => void;
  disabled: boolean;
  label?: string;
}) {
  const [text, setText] = useState(String(value)),
    [error, setError] = useState("");
  const id = useId();
  useEffect(() => {
    setText(String(value));
    setError("");
  }, [value]);
  function apply() {
    const parsed = parsePdfZoom(text);
    if (parsed === null) {
      setError(
        `Enter a whole-number percentage from ${MIN_PDF_ZOOM} to ${MAX_PDF_ZOOM}.`,
      );
      return;
    }
    setError("");
    setText(String(parsed));
    if (parsed !== value) change(parsed);
  }
  function step(direction: -1 | 1) {
    const next = stepPdfZoom(parsePdfZoom(text) ?? value, direction);
    setError("");
    setText(String(next));
    if (next !== value) change(next);
  }
  return (
    <div className="pdf-zoom-control">
      <div
        className="pdf-zoom-buttons"
        role="group"
        aria-label={label + " controls"}
      >
        <button
          type="button"
          className="icon"
          aria-label="Zoom out"
          disabled={disabled || value <= MIN_PDF_ZOOM}
          onPointerDown={(e) => e.preventDefault()}
          onClick={() => step(-1)}
        >
          <Minus size={16} />
        </button>
        <label className="pdf-zoom-input">
          <input
            aria-label={label}
            type="text"
            inputMode="numeric"
            value={text}
            disabled={disabled}
            aria-invalid={!!error}
            aria-describedby={error ? id : undefined}
            onChange={(e) => {
              setText(e.target.value);
              setError("");
            }}
            onBlur={apply}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                apply();
              }
              if (e.key === "Escape") {
                e.preventDefault();
                setText(String(value));
                setError("");
              }
            }}
          />
          <span aria-hidden="true">%</span>
        </label>
        <button
          type="button"
          className="icon"
          aria-label="Zoom in"
          disabled={disabled || value >= MAX_PDF_ZOOM}
          onPointerDown={(e) => e.preventDefault()}
          onClick={() => step(1)}
        >
          <Plus size={16} />
        </button>
      </div>
      {error && (
        <small className="zoom-error" role="alert" id={id}>
          {error}
        </small>
      )}
    </div>
  );
}
