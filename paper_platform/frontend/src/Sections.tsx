import { useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  FlaskConical,
  Folder,
} from "lucide-react";
import {
  sectionExperiments,
  unassignedExperiments,
  type Experiment,
  type SectionTab,
} from "./sections";

type Save = (
  command: Record<string, unknown>,
  note: string,
  base: string,
) => Promise<void>;

export function ExperimentTree({
  sections,
  experiments,
  selected,
  focused,
  openSection,
  openExperiment,
  openAll,
}: {
  sections: SectionTab[];
  experiments: Experiment[];
  selected?: string;
  focused: string;
  openSection: (id: string) => void;
  openExperiment: (id: string, section?: string) => void;
  openAll: () => void;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  useEffect(() => {
    if (selected) setExpanded((old) => new Set([...old, selected]));
  }, [selected]);
  function toggle(id: string) {
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
  function children(items: Experiment[], section?: string) {
    return (
      <ul className="experiment-tree-leaves">
        {items.length ? (
          items.map((ex) => (
            <li key={ex.id}>
              <button
                className={
                  focused === ex.id && selected === section ? "active" : ""
                }
                onClick={() => openExperiment(ex.id, section)}
                title={ex.title}
              >
                <FlaskConical size={14} />
                <span>
                  Experiment {ex.number || ""}: {ex.title}
                </span>
              </button>
            </li>
          ))
        ) : (
          <li className="tree-empty">No experiments yet</li>
        )}
      </ul>
    );
  }
  const unassigned = unassignedExperiments(experiments, sections);
  return (
    <div className="experiment-tree" aria-label="Experiment sections">
      <button className="tree-all" onClick={openAll}>
        <FlaskConical size={15} />
        All experiments <span className="tree-count">{experiments.length}</span>
      </button>
      <ul>
        {sections.map((section) => {
          const items = sectionExperiments(experiments, section.id),
            isOpen = expanded.has(section.id);
          return (
            <li key={section.id}>
              <div className="tree-node">
                <button
                  className="tree-toggle"
                  aria-expanded={isOpen}
                  aria-label={`${isOpen ? "Collapse" : "Expand"} section: ${section.title}`}
                  onClick={() => toggle(section.id)}
                >
                  {isOpen ? (
                    <ChevronDown size={15} />
                  ) : (
                    <ChevronRight size={15} />
                  )}
                </button>
                <button
                  className={
                    selected === section.id ? "active tree-title" : "tree-title"
                  }
                  onClick={() => openSection(section.id)}
                  title={section.title}
                >
                  <Folder size={15} />
                  <span className="section-nav-title">{section.title}</span>
                  <span className="tree-count" aria-hidden="true">
                    {items.length}
                  </span>
                </button>
              </div>
              {isOpen && children(items, section.id)}
            </li>
          );
        })}
        {!!unassigned.length && (
          <li>
            <button
              className="tree-unassigned"
              aria-expanded={expanded.has("unassigned")}
              onClick={() => toggle("unassigned")}
            >
              {expanded.has("unassigned") ? (
                <ChevronDown size={15} />
              ) : (
                <ChevronRight size={15} />
              )}
              Unassigned experiments{" "}
              <span className="tree-count">{unassigned.length}</span>
            </button>
            {expanded.has("unassigned") && children(unassigned)}
          </li>
        )}
      </ul>
    </div>
  );
}

export function SectionForm({
  tab,
  staging = false,
  base,
  paperId,
  manuscript,
  pageCount,
  save,
  close,
}: {
  tab?: SectionTab;
  staging?: boolean;
  base: string;
  paperId: string;
  manuscript?: string;
  pageCount: (url: string) => Promise<number>;
  save: Save;
  close: () => void;
}) {
  const [pinnedBase] = useState(base),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [linked, setLinked] = useState(!!tab?.paper_link),
    [page, setPage] = useState(String(tab?.paper_link?.page || 1));
  const [linkChanged, setLinkChanged] = useState(false),
    [pages, setPages] = useState<number | null>(null),
    [pageError, setPageError] = useState("");
  const stale =
    !!tab?.paper_link && tab.paper_link.manuscript_sha256 !== manuscript;
  const url = manuscript
    ? `/api/papers/${paperId}/artifacts/${manuscript}/`
    : "";
  useEffect(() => {
    let live = true;
    setPages(null);
    setPageError("");
    if (url)
      void pageCount(url)
        .then((count) => {
          if (live) setPages(count);
        })
        .catch(() => {
          if (live)
            setPageError(
              "Could not read this PDF. Check the paper preview before setting a link.",
            );
        });
    return () => {
      live = false;
    };
  }, [url]);
  return (
    <form
      className="editor-form"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setError("");
        const updateLink = !tab || linkChanged;
        const number = Number(page);
        if (
          linked &&
          updateLink &&
          (!manuscript ||
            !pages ||
            !Number.isInteger(number) ||
            number < 1 ||
            number > Math.min(pages, 10000))
        ) {
          setError(
            pages
              ? `Choose a PDF page from 1 to ${Math.min(pages, 10000)}.`
              : "Wait for the manuscript page count before saving a paper link.",
          );
          return;
        }
        setBusy(true);
        try {
          await save(
            {
              type: "tab",
              ...(tab ? { id: tab.id } : {}),
              title: form.get("title"),
              description: form.get("description"),
              ...(updateLink
                ? { paper_link: linked ? { page: number } : null }
                : {}),
            },
            String(form.get("note")),
            pinnedBase,
          );
          close();
        } catch (problem) {
          setError((problem as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        Section title
        <input
          name="title"
          required
          maxLength={80}
          defaultValue={tab?.title}
          placeholder="e.g. 3. Results"
          disabled={busy}
        />
      </label>
      <label>
        Section description
        <textarea
          name="description"
          maxLength={10000}
          defaultValue={tab?.description}
          placeholder="Explain how these experiments support the paper."
          disabled={busy}
        />
      </label>
      <fieldset className="section-paper-link">
        <legend>Paper section</legend>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={linked}
            disabled={busy || (!manuscript && !linked)}
            onChange={(event) => {
              setLinked(event.target.checked);
              setLinkChanged(true);
            }}
          />
          Link to a page in the paper
        </label>
        {!manuscript && (
          <small>Attach a manuscript to set a paper destination.</small>
        )}
        {linked && (
          <>
            <label>
              Paper PDF page
              <input
                aria-label="Paper PDF page"
                type="number"
                min={1}
                step={1}
                max={stale && !linkChanged ? 10000 : pages || 10000}
                value={page}
                disabled={busy || !manuscript}
                onChange={(event) => {
                  setPage(event.target.value);
                  setLinkChanged(true);
                }}
              />
            </label>
            <small>
              Use the PDF page containing this section, starting at 1.{" "}
              {pages ? `The current paper has ${pages} pages.` : ""}
            </small>
            {url && (
              <a
                href={url + "#page=" + (Number(page) || 1)}
                target="_blank"
                rel="noreferrer"
              >
                Open current paper to check the page
              </a>
            )}
            {pageError && (
              <p role="alert" className="error">
                {pageError}
              </p>
            )}
            {stale && !linkChanged && (
              <div className="banner section-link-warning">
                This link belongs to an earlier manuscript. It will keep opening
                that version until you update it.
                <button
                  type="button"
                  disabled={busy || !pages}
                  onClick={() => setLinkChanged(true)}
                >
                  Use current paper
                </button>
              </div>
            )}
            {linkChanged && (
              <small>
                The link will be saved against the manuscript shown when this
                form was opened.
              </small>
            )}
          </>
        )}
      </fieldset>
      {!staging && (
        <label>
          Commit comment
          <input
            name="note"
            required
            maxLength={1000}
            defaultValue={
              tab ? "Updated experiment section" : "Created experiment section"
            }
            disabled={busy}
          />
        </label>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? "Saving…" : "Save section"}
      </button>
      <small>
        {staging
          ? "Section details stay in the proposal until it is approved and committed."
          : "Section details, paper links and experiment assignments are saved in this branch’s commit history."}
      </small>
    </form>
  );
}

export function SectionMembershipForm({
  section,
  experiments,
  base,
  save,
  close,
  removing = false,
}: {
  section: SectionTab;
  experiments: Experiment[];
  base: string;
  save: Save;
  close: () => void;
  removing?: boolean;
}) {
  const [pinnedBase] = useState(base),
    [selected, setSelected] = useState(
      () =>
        new Set(sectionExperiments(experiments, section.id).map((ex) => ex.id)),
    );
  const [query, setQuery] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <form
      className="editor-form"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true);
        setError("");
        try {
          await save(
            removing
              ? { type: "tab_remove", id: section.id }
              : {
                  type: "tab_experiments",
                  id: section.id,
                  experiment_ids: [...selected],
                },
            String(form.get("note")),
            pinnedBase,
          );
          close();
        } catch (problem) {
          setError((problem as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      {removing ? (
        <p>
          Remove <strong>{section.title}</strong> from the section tree? Its{" "}
          {selected.size} experiments remain in All experiments and any other
          linked sections. Evidence, comments and earlier commits are retained.
        </p>
      ) : (
        <>
          <p>
            Select the experiments supporting <strong>{section.title}</strong>.
            An experiment may belong to several sections.
          </p>
          <label>
            Find experiments
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              disabled={busy}
            />
          </label>
          <div className="section-experiment-picker">
            {experiments
              .filter((ex) =>
                `${ex.number || ""} ${ex.title}`
                  .toLowerCase()
                  .includes(query.toLowerCase()),
              )
              .map((ex) => (
                <label className="checkbox-label" key={ex.id}>
                  <input
                    type="checkbox"
                    checked={selected.has(ex.id)}
                    disabled={busy}
                    onChange={(event) => {
                      setSelected((old) => {
                        const next = new Set(old);
                        if (event.target.checked) next.add(ex.id);
                        else next.delete(ex.id);
                        return next;
                      });
                    }}
                  />
                  <span>
                    Experiment {ex.number || ""}: {ex.title}
                  </span>
                </label>
              ))}
            {!experiments.length && (
              <p>
                No experiments yet. Create one using Add experiment in this
                section.
              </p>
            )}
          </div>
          <small>{selected.size} selected</small>
        </>
      )}
      <label>
        Commit comment
        <input
          name="note"
          required
          maxLength={1000}
          disabled={busy}
          defaultValue={
            removing
              ? "Removed experiment section"
              : "Updated section experiments"
          }
        />
      </label>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button className={removing ? "danger" : "primary"} disabled={busy}>
        {busy
          ? "Saving…"
          : removing
            ? "Remove section"
            : "Save experiment links"}
      </button>
    </form>
  );
}
