import { useId, useRef, useState, type ReactNode } from "react";

type Section = { id: string; label: string; content: ReactNode };

export function SettingsTabs({ sections }: { sections: Section[] }) {
  const prefix = useId();
  const [selected, setSelected] = useState(sections[0].id);
  const active = sections.some((section) => section.id === selected)
    ? selected
    : sections[0].id;
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  return (
    <div className="settings-sections">
      <div
        className="settings-tabs"
        role="tablist"
        aria-label="Account settings sections"
      >
        {sections.map(({ id, label }, index) => (
          <button
            key={id}
            ref={(node) => {
              if (node) buttons.current.set(id, node);
              else buttons.current.delete(id);
            }}
            type="button"
            role="tab"
            id={`${prefix}-tab-${id}`}
            aria-selected={active === id}
            aria-controls={`${prefix}-panel-${id}`}
            tabIndex={active === id ? 0 : -1}
            onClick={() => setSelected(id)}
            onKeyDown={(event) => {
              const next =
                event.key === "ArrowRight"
                  ? (index + 1) % sections.length
                  : event.key === "ArrowLeft"
                    ? (index + sections.length - 1) % sections.length
                    : event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? sections.length - 1
                        : null;
              if (next === null) return;
              event.preventDefault();
              setSelected(sections[next].id);
              buttons.current
                .get(sections[next].id)
                ?.focus({ preventScroll: true });
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {sections.map(({ id, content }) => (
        <div
          key={id}
          className="settings-panel"
          role="tabpanel"
          id={`${prefix}-panel-${id}`}
          aria-labelledby={`${prefix}-tab-${id}`}
          hidden={active !== id}
          tabIndex={0}
        >
          {content}
        </div>
      ))}
    </div>
  );
}
