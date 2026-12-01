import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  GitBranch,
  Pencil,
  X,
  Bold,
  Italic,
  Heading2,
  List,
  Check,
  Eye,
  FileDiff,
} from "lucide-react";
import { getDocument } from "pdfjs-dist";
import type { Branch } from "./Review";
import { useEditorDraft, EditorDraftStatus } from "./EditorDraft";
import { editablePdfText, pageText } from "./manuscriptText";
import { toLatex, sourceDiff, type Source } from "./latexSource";
import { SourceEditor, revealSource } from "./SourceEditor";
import { previewStatus } from "./previewStatus";
import {
  hasManuscriptChanges,
  manuscriptProblem,
  branchProblem,
} from "./editorValidation";
import {
  sourceLine,
  lineForPage,
  lineRange,
  pageForLine,
  type DraftPreview,
  type PdfNavigation,
  type SourcePage,
} from "./previewNavigation";

export type { Source } from "./latexSource";
type RecordData = {
  id: string;
  branch: string;
  current_branch?: string;
  state: {
    title: string;
    description: string;
    synthetic: boolean;
    manuscript: null | { sha256: string; name: string; source?: Source };
  };
};
type Request = <T>(
  path: string,
  method?: string,
  body?: unknown,
  key?: string,
) => Promise<T>;
type Props = {
  paperId: string;
  initialBranch: string;
  branches: Branch[];
  root: boolean;
  username: string;
  autoCompile: boolean;
  setAutoCompile: (value: boolean) => void;
  preferenceSaving: boolean;
  preferenceError: string;
  request: Request;
  preview: (body: unknown) => Promise<DraftPreview>;
  renderPdf: (
    url: string,
    navigation?: PdfNavigation,
    pageChanged?: (page: number) => void,
  ) => ReactNode;
  close: () => void;
  committed: (record: RecordData) => Promise<void>;
};

export function PaperEditor({
  paperId,
  initialBranch,
  branches,
  root,
  username,
  autoCompile,
  setAutoCompile,
  preferenceSaving,
  preferenceError,
  request,
  preview,
  renderPdf,
  close: closeEditor,
  committed,
}: Props) {
  function canSaveTo(value: string) {
    return value === "master"
      ? root
      : branches.some((item) => item.name === value && item.can_edit === true);
  }
  const [base, setBase] = useState<RecordData | null>(null),
    [branch, setBranch] = useState(initialBranch),
    [title, setTitle] = useState(""),
    [body, setBody] = useState(""),
    [mode, setMode] = useState<Source["format"]>("latex"),
    [description, setDescription] = useState("");
  const [newBranch, setNewBranch] = useState(!canSaveTo(initialBranch)),
    [name, setName] = useState(`draft/${username}-${Date.now().toString(36)}`);
  const [step, setStep] = useState<"edit" | "commit">("edit"),
    [note, setNote] = useState(""),
    [busy, setBusy] = useState(false),
    [publishing, setPublishing] = useState(false),
    [error, setError] = useState(""),
    [stale, setStale] = useState(false);
  const [pdf, setPdf] = useState(""),
    [previewed, setPreviewed] = useState(""),
    [imported, setImported] = useState(false),
    [discard, setDiscard] = useState(false),
    [switchTo, setSwitchTo] = useState("");
  const [initialText, setInitialText] = useState<Source>({
      format: "latex",
      title: "",
      body: "",
    }),
    [loadingText, setLoadingText] = useState(true),
    [showPreview, setShowPreview] = useState(false),
    [showDiff, setShowDiff] = useState(false),
    [compiling, setCompiling] = useState(false);
  const [mapping, setMapping] = useState<SourcePage[]>([]),
    [viewedPage, setViewedPage] = useState(1),
    [activeLine, setActiveLine] = useState(1),
    [followEdits, setFollowEdits] = useState(true),
    [navigation, setNavigation] = useState<PdfNavigation>(),
    [failedSignature, setFailedSignature] = useState("");
  const [latest, setLatest] = useState<RecordData | null>(null),
    [reviewed, setReviewed] = useState(false);
  const skipFollow = useRef(false);
  const textarea = useRef<HTMLTextAreaElement>(null),
    discardDialog = useRef<HTMLDialogElement>(null),
    extraction = useRef<ReturnType<typeof getDocument> | null>(null),
    header = useRef<HTMLElement>(null),
    titlearea = useRef<HTMLTextAreaElement>(null),
    live = useRef(true),
    objectUrl = useRef(""),
    lastAttempt = useRef(""),
    currentSignature = useRef(""),
    compileSequence = useRef(0),
    retry = useRef<{ signature: string; key: string } | null>(null);
  const source: Source = { format: mode, title, body };
  const [agentCompile, setAgentCompile] = useState(false);
  const signature = JSON.stringify({ base: base?.id, source });
  const compileError = failedSignature === signature ? error : "";
  const previewVisible = step === "commit" || showPreview;
  currentSignature.current = signature;
  const diff = useMemo(
    () => (showDiff ? sourceDiff(initialText, source) : []),
    [showDiff, initialText, signature],
  );
  const dirty =
    !!base &&
    (mode !== initialText.format ||
      title !== initialText.title ||
      description !== base.state.description ||
      body !== initialText.body);
  const sharedDraft = useEditorDraft({
    paperId,
    branch,
    base: base?.id || "",
    kind: "paper",
    payload: {
      document: source,
      description,
      compile_error: failedSignature === signature ? error : "",
    },
    request,
    enabled: !loadingText && !!base,
    apply: (payload) => {
      const updated = payload.document as Source;
      setTitle(updated.title);
      setBody(updated.body);
      setMode(updated.format);
      setDescription(String(payload.description || ""));
      setError("");
      setFailedSignature("");
      setPreviewed("");
      setShowPreview(true);
      setAgentCompile(true);
    },
  });
  function close() {
    void sharedDraft.finish();
    closeEditor();
  }
  useEffect(() => {
    if (!agentCompile || compiling || loadingText || !base) return;
    setAgentCompile(false);
    void makePreview().catch((problem) => {
      if (live.current) setError(problem.message);
    });
  }, [agentCompile, compiling, loadingText, signature]);
  const protectedMaster = !root && branch === "master";
  const protectedBranch = !canSaveTo(branch);
  const target = newBranch ? name : branch;
  const sourceProblem = manuscriptProblem(source);
  const destinationProblem = branchProblem(
    newBranch,
    name,
    branches.map((b) => b.name),
  );
  const changedFromPublication =
    !!base &&
    (description !== base.state.description ||
      hasManuscriptChanges(
        base.state.title,
        base.state.manuscript?.source,
        source,
      ));
  const doneBlocker =
    loadingText || !base
      ? "Loading manuscript…"
      : compiling
        ? "Compiling draft…"
        : busy
          ? "Finishing the current action…"
          : "";
  const commitProblem =
    sourceProblem ||
    destinationProblem ||
    (protectedBranch && !newBranch
      ? "Choose a new branch or a branch you created to save content changes."
      : "") ||
    (stale && !newBranch
      ? "This branch changed. Compare the latest revision or choose a new branch."
      : "") ||
    (!changedFromPublication
      ? "No paper changes to commit. Use Back to editing to make a change."
      : "") ||
    (previewed !== signature || failedSignature === signature
      ? "Compile this draft successfully before committing."
      : "") ||
    (!note.trim() ? "Add a commit comment to enable Commit changes." : "");
  async function loadBranch(value: string) {
    setBusy(true);
    setLoadingText(true);
    setError("");
    try {
      const r = await request<RecordData>(
        `papers/${paperId}/?branch=${encodeURIComponent(value)}`,
      );
      if (!live.current) return;
      let text: Source = {
        format: r.state.manuscript?.source?.format || "latex",
        title: r.state.manuscript?.source?.title || r.state.title,
        body: r.state.manuscript?.source?.body || "",
      };
      let converted = false;
      if (r.state.manuscript && !r.state.manuscript.source) {
        try {
          const extracted = await readPdf(r);
          text = {
            format: "latex",
            title: extracted.title,
            body: toLatex(extracted.body),
          };
          converted = true;
        } catch (e) {
          if (live.current) setError((e as Error).message);
        }
      }
      if (!live.current) return;
      if (!r.state.manuscript) text.body = toLatex("");
      setBase(r);
      setBranch(value);
      setTitle(text.title);
      setDescription(r.state.description);
      setBody(text.body);
      setMode(text.format);
      setInitialText(text);
      setNewBranch(!canSaveTo(value));
      setNote("");
      setStep("edit");
      setStale(false);
      setLatest(null);
      setImported(converted);
      setShowPreview(false);
      setShowDiff(false);
      setPreviewed("");
      setPdf("");
      setMapping([]);
      setNavigation(undefined);
      setActiveLine(1);
      setFailedSignature("");
      setSwitchTo("");
    } catch (e) {
      if (live.current) setError((e as Error).message);
    } finally {
      if (live.current) {
        setBusy(false);
        setLoadingText(false);
      }
    }
  }
  useEffect(() => {
    live.current = true;
    void loadBranch(initialBranch);
    return () => {
      live.current = false;
      void extraction.current?.destroy();
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
    };
  }, []);
  useEffect(() => {
    if (discard) discardDialog.current?.showModal();
  }, [discard]);
  useEffect(() => {
    const element = header.current;
    if (!element) return;
    const resize = new ResizeObserver(() =>
      element.parentElement?.style.setProperty(
        "--editor-header-height",
        `${element.offsetHeight}px`,
      ),
    );
    resize.observe(element);
    return () => resize.disconnect();
  }, []);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useLayoutEffect(() => {
    const el = titlearea.current;
    if (step !== "edit" || loadingText || !el) return;
    const resize = () => {
      // Measure out of flow; never temporarily shrink the focused field.
      const measure = el.cloneNode() as HTMLTextAreaElement;
      measure.value = el.value;
      Object.assign(measure.style, {
        position: "absolute",
        visibility: "hidden",
        height: "0",
        minHeight: "0",
        width: `${el.getBoundingClientRect().width}px`,
      });
      measure.tabIndex = -1;
      measure.removeAttribute("aria-label");
      el.parentElement!.append(measure);
      el.style.height = `${measure.scrollHeight}px`;
      measure.remove();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(el.parentElement!);
    return () => observer.disconnect();
  }, [title, step, loadingText, showPreview]);
  useEffect(() => {
    if (failedSignature && failedSignature !== signature) {
      setFailedSignature("");
      setError("");
      lastAttempt.current = "";
    }
  }, [signature, failedSignature]);
  useEffect(() => {
    if (
      !autoCompile ||
      step !== "edit" ||
      busy ||
      compiling ||
      loadingText ||
      !base ||
      !title.trim() ||
      !body.trim() ||
      previewed === signature ||
      lastAttempt.current === signature
    )
      return;
    const timer = window.setTimeout(() => {
      setShowPreview(true);
      void makePreview().catch(() => {});
    }, 3000);
    return () => window.clearTimeout(timer);
  }, [autoCompile, step, busy, compiling, loadingText, signature, previewed]);
  const editPage =
    previewed === signature ? pageForLine(mapping, activeLine) : null;
  function goToEdit() {
    if (editPage && pdf)
      setNavigation((previous) => ({
        page: editPage,
        request: (previous?.request || 0) + 1,
      }));
  }
  useEffect(() => {
    if (skipFollow.current) {
      skipFollow.current = false;
      return;
    }
    if (followEdits) goToEdit();
  }, [followEdits, activeLine, previewed, signature, mapping, pdf]);
  const viewedLine =
    previewed === signature ? lineForPage(mapping, viewedPage) : null;
  function findPageInSource() {
    if (!textarea.current || !viewedLine) return;
    const range = lineRange(body, viewedLine);
    if (activeLine !== viewedLine) skipFollow.current = true;
    revealSource(textarea.current, range.start, range.end);
    setActiveLine(viewedLine);
  }
  function trackSelection(element: HTMLTextAreaElement) {
    setActiveLine(sourceLine(element.value, element.selectionStart));
  }
  async function makePreview() {
    if (!base) return false;
    const sequence = ++compileSequence.current;
    lastAttempt.current = signature;
    setCompiling(true);
    setError("");
    try {
      const result = await preview({
        branch,
        expected_head: base.id,
        document: source,
        include_source_map: true,
      });
      if (
        !live.current ||
        currentSignature.current !== signature ||
        compileSequence.current !== sequence
      )
        return false;
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
      objectUrl.current = URL.createObjectURL(result.pdf);
      setPdf(objectUrl.current);
      setPreviewed(signature);
      setMapping(result.sourceMap);
      setFailedSignature("");
      return true;
    } catch (e) {
      if (live.current && currentSignature.current === signature) {
        setFailedSignature(signature);
        setError((e as Error).message);
      }
      throw e;
    } finally {
      if (live.current && compileSequence.current === sequence)
        setCompiling(false);
    }
  }
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      if (live.current) setError((e as Error).message);
    } finally {
      if (live.current) setBusy(false);
    }
  }
  async function readPdf(record: RecordData) {
    if (!record.state.manuscript)
      return { title: record.state.title, body: "" };
    const task = getDocument({
      url: `/api/papers/${paperId}/artifacts/${record.state.manuscript.sha256}/`,
    });
    extraction.current = task;
    try {
      const document = await task.promise;
      if (document.numPages > 100)
        throw Error(
          "This PDF exceeds the editor's 100-page limit. Paste the text you want to edit.",
        );
      const pages: string[] = [];
      for (let n = 1; n <= document.numPages; n++) {
        if (!live.current) throw Error("Editor closed");
        const page = await document.getPage(n),
          content = await page.getTextContent();
        pages.push(pageText(content.items));
      }
      const metadata = await document.getMetadata().catch(() => null);
      return editablePdfText(
        pages,
        record.state.title,
        (metadata?.info as { Title?: unknown } | undefined)?.Title,
      );
    } finally {
      if (extraction.current === task) extraction.current = null;
      await task.destroy();
    }
  }
  function format(before: string, after = "") {
    const el = textarea.current;
    if (!el) return;
    const a = el.selectionStart,
      b = el.selectionEnd;
    const prefix = after
      ? before
      : (a > 0 && body[a - 1] !== "\n" ? "\n" : "") + before;
    setBody(
      body.slice(0, a) + prefix + body.slice(a, b) + after + body.slice(b),
    );
    requestAnimationFrame(() => {
      el.focus({ preventScroll: true });
      el.setSelectionRange(a + prefix.length, b + prefix.length);
    });
  }
  async function save() {
    if (!base) return;
    if (commitProblem) throw new Error(commitProblem);
    await sharedDraft.prepareCommit();
    const envelope = {
      branch,
      expected_head: base.id,
      new_branch: newBranch ? name : null,
      document: source,
      description,
      note,
    };
    const sign = JSON.stringify(envelope);
    if (retry.current?.signature !== sign)
      retry.current = { signature: sign, key: crypto.randomUUID() };
    setPublishing(true);
    try {
      const r = await request<RecordData>(
        `papers/${paperId}/edit/`,
        "POST",
        envelope,
        retry.current.key,
      );
      retry.current = null;
      await sharedDraft.finish();
      await committed(r);
    } catch (e) {
      if ((e as { status?: number }).status === 409) setStale(true);
      throw e;
    } finally {
      if (live.current) setPublishing(false);
    }
  }
  return (
    <div
      className="paper-editor-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Edit paper"
    >
      <header className="paper-editor-header" ref={header}>
        <div>
          <span className="eyebrow">
            {step === "edit" ? "WORKING DRAFT" : "REVIEW & COMMIT"}
          </span>
          <h2>
            <Pencil size={19} />
            {step === "edit" ? "Edit paper" : "Describe your changes"}
          </h2>
        </div>
        <div className="editor-actions">
          {step === "edit" && (
            <>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={autoCompile}
                  disabled={preferenceSaving}
                  aria-label="Continuous preview (after 3 seconds idle)"
                  onChange={(e) => {
                    setAutoCompile(e.target.checked);
                    if (e.target.checked) setShowPreview(true);
                  }}
                />
                Continuous preview · after 3 seconds idle
              </label>
              {preferenceError && <small role="alert">{preferenceError}</small>}
              <button
                disabled={
                  busy ||
                  compiling ||
                  loadingText ||
                  !base ||
                  !title.trim() ||
                  !body.trim()
                }
                onClick={() => {
                  setShowPreview(true);
                  void makePreview().catch(() => {});
                }}
              >
                <Eye size={15} />
                {compiling ? "Compiling…" : "Compile preview"}
              </button>
              {(showPreview || pdf) && (
                <button onClick={() => setShowPreview(!showPreview)}>
                  {showPreview ? "Hide PDF preview" : "View temporary PDF"}
                </button>
              )}
            </>
          )}
          {step === "commit" && (
            <button disabled={busy} onClick={() => setStep("edit")}>
              Back to editing
            </button>
          )}
          <button
            disabled={publishing}
            onClick={() => (dirty ? setDiscard(true) : close())}
          >
            <X size={15} />
            Cancel
          </button>
          {step === "edit" ? (
            <button
              className="primary"
              disabled={!!doneBlocker}
              aria-describedby={
                doneBlocker ? "editor-action-status" : undefined
              }
              onClick={() =>
                void act(async () => {
                  if (sourceProblem) throw new Error(sourceProblem);
                  if (
                    (previewed !== signature ||
                      failedSignature === signature) &&
                    !(await makePreview())
                  )
                    return;
                  setShowDiff(false);
                  setStep("commit");
                })
              }
            >
              Done
            </button>
          ) : (
            <>
              <button
                disabled={busy}
                aria-pressed={showDiff}
                onClick={() => setShowDiff(!showDiff)}
              >
                <FileDiff size={16} />
                {showDiff ? "Hide diff" : "View diff"}
              </button>
              <button
                className="primary"
                disabled={busy || !!commitProblem}
                aria-describedby={
                  commitProblem ? "editor-commit-status" : undefined
                }
                onClick={() => void act(save)}
              >
                <Check size={16} />
                {busy ? "Saving…" : "Commit changes"}
              </button>
            </>
          )}
          {step === "edit" && doneBlocker && (
            <small id="editor-action-status" role="status">
              {doneBlocker}
            </small>
          )}
        </div>
      </header>
      {step === "commit" && commitProblem && (
        <p className="editor-notice" id="editor-commit-status" role="status">
          {commitProblem}
        </p>
      )}
      {error && (!compileError || !previewVisible) && (
        <div className="banner error" role="alert">
          {failedSignature === signature && (
            <strong>
              This draft cannot be committed until it compiles successfully.
              {"\n"}
            </strong>
          )}
          {error}
        </div>
      )}
      {discard && (
        <dialog
          ref={discardDialog}
          className="editor-discard-dialog"
          aria-labelledby="discard-paper-title"
          onCancel={(event) => {
            event.preventDefault();
            setDiscard(false);
          }}
        >
          <h3 id="discard-paper-title">Discard this unsaved draft?</h3>
          <p>
            Your unpublished edits will be discarded. The saved paper stays
            unchanged.
          </p>
          <div className="editor-actions">
            <button autoFocus onClick={() => setDiscard(false)}>
              Keep editing
            </button>
            <button onClick={close}>Discard draft</button>
          </div>
        </dialog>
      )}
      {switchTo && (
        <div className="banner">
          <span>Switch to {switchTo} and discard the current draft?</span>
          <button onClick={() => setSwitchTo("")}>Keep current draft</button>
          <button onClick={() => void loadBranch(switchTo)}>
            Switch and discard
          </button>
        </div>
      )}
      <EditorDraftStatus draft={sharedDraft} />
      <div className="editor-branch-bar">
        <GitBranch size={17} />
        <label>
          Edit branch
          <select
            aria-label="Edit branch"
            value={branch}
            disabled={busy || step === "commit"}
            onChange={(e) =>
              dirty
                ? setSwitchTo(e.target.value)
                : void loadBranch(e.target.value)
            }
          >
            {branches
              .filter((b) => !b.review)
              .map((b) => (
                <option key={b.name}>{b.name}</option>
              ))}
          </select>
        </label>
        <label>
          Save changes to
          <select
            aria-label="Save changes to"
            value={newBranch ? "new" : "existing"}
            disabled={busy}
            onChange={(e) => setNewBranch(e.target.value === "new")}
          >
            <option value="existing" disabled={protectedBranch}>
              {branch}
              {protectedMaster
                ? " (root and root’s agents only)"
                : protectedBranch
                  ? " (branch owner and their agents only)"
                  : ""}
            </option>
            <option value="new">Create a new branch</option>
          </select>
        </label>
        {newBranch && (
          <label>
            New branch name
            <input
              aria-label="Draft branch name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={busy}
              maxLength={80}
            />
          </label>
        )}
        <small>
          {base ? "Starting at " + base.id.slice(0, 8) : "Loading branch…"} ·{" "}
          {dirty
            ? "Unsaved changes"
            : changedFromPublication
              ? "Editable source ready to save"
              : "No changes yet"}
        </small>
      </div>
      {protectedMaster && (
        <p className="editor-notice">
          Master is protected. Save on a working branch, then ask root to merge
          your changes.
        </p>
      )}
      {protectedBranch && !protectedMaster && (
        <p className="editor-notice">
          This branch belongs to another participant. Save your edits on a new
          branch.
        </p>
      )}
      {stale && (
        <div className="editor-stale">
          <strong>Your draft has been kept.</strong>
          <p>
            Create a new branch from the original revision, or compare the
            latest revision before continuing on this branch.
          </p>
          <button
            disabled={busy}
            onClick={() =>
              void act(async () => {
                setLatest(
                  await request<RecordData>(
                    `papers/${paperId}/?branch=${encodeURIComponent(branch)}`,
                  ),
                );
                setReviewed(false);
              })
            }
          >
            Compare latest revision
          </button>
          {latest && (
            <>
              <h3>Latest paper: {latest.state.title}</h3>
              <pre>
                {latest.state.manuscript?.source?.body ||
                  "The latest revision contains a PDF without editable text."}
              </pre>
              {latest.state.manuscript && (
                <a
                  href={`/api/papers/${paperId}/artifacts/${latest.state.manuscript.sha256}/`}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open latest PDF
                </a>
              )}
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={reviewed}
                  onChange={(e) => setReviewed(e.target.checked)}
                />
                I reviewed the latest paper and want to apply my draft over it.
              </label>
              <button
                disabled={!reviewed || busy}
                onClick={() =>
                  void act(async () => {
                    const retained = latest.state.manuscript?.source;
                    const extracted = retained ? null : await readPdf(latest);
                    setBase(latest);
                    setInitialText(
                      retained || {
                        format: "latex",
                        title: extracted!.title,
                        body: toLatex(extracted!.body),
                      },
                    );
                    setImported(!retained && !!latest.state.manuscript);
                    setLatest(null);
                    setStale(false);
                    setError("");
                    setStep("edit");
                    setPreviewed("");
                  })
                }
              >
                Use reviewed revision as base
              </button>
            </>
          )}
        </div>
      )}
      {loadingText && (
        <p className="editor-loading" role="status">
          Loading manuscript text…
        </p>
      )}
      {step === "commit" && showDiff && (
        <section className="source-diff" aria-label="Source diff">
          <h3>
            Changes from {branch} · {base?.id.slice(0, 8)}
          </h3>
          <p>
            − Removed · + Added
            {imported
              ? " · Compared with text extracted from the starting PDF and converted to LaTeX."
              : ""}
          </p>
          <pre>
            {diff.map((line, i) => (
              <span className={line.kind} key={i}>
                {line.kind === "added"
                  ? "+"
                  : line.kind === "removed"
                    ? "−"
                    : " "}{" "}
                {line.text}
                {"\n"}
              </span>
            ))}
          </pre>
        </section>
      )}
      {base && !loadingText && (
        <div
          className={
            "paper-editor-columns" +
            (step === "edit" && !showPreview ? " text-only" : "")
          }
        >
          <section className="editor-writing">
            {step === "commit" ? (
              <div className="commit-composer">
                <span className="eyebrow">ONE PAPER REVISION</span>
                <h3>Commit to {target}</h3>
                <p>
                  Your manuscript text and generated PDF will be saved together.
                </p>
                {imported && (
                  <p className="editor-notice">
                    This commit adds editable LaTeX source converted from the
                    PDF. Check its formatting in the preview before committing.
                  </p>
                )}
                <dl>
                  <dt>Title</dt>
                  <dd>{title}</dd>
                  <dt>Manuscript</dt>
                  <dd>{body.length.toLocaleString()} characters</dd>
                  <dt>Branch</dt>
                  <dd>
                    {newBranch ? "New branch: " : ""}
                    {target}
                  </dd>
                </dl>
                <label>
                  Commit comment
                  <textarea
                    autoFocus
                    aria-label="Commit comment"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    maxLength={1000}
                    placeholder="What changed, and why?"
                    disabled={busy}
                  />
                </label>
                <p className="muted">
                  The comment appears with your name in the paper history.
                  Nothing is committed until you click Commit changes.
                </p>
              </div>
            ) : (
              <>
                <label className="paper-title-label">
                  <span className="editor-field-label">Paper title</span>
                  <textarea
                    ref={titlearea}
                    rows={1}
                    className="paper-title-input"
                    aria-label="Paper title"
                    value={title}
                    onFocus={() => setActiveLine(0)}
                    onChange={(e) => {
                      setTitle(e.target.value);
                      setActiveLine(0);
                    }}
                    maxLength={240}
                    disabled={busy}
                  />
                </label>
                <div className="editor-format" aria-label="Text formatting">
                  <strong>
                    {mode === "latex" ? "LaTeX source" : "Markdown source"}
                  </strong>
                  {mode === "markdown" && (
                    <button
                      disabled={busy}
                      onClick={() => {
                        setMode("latex");
                        setBody(toLatex(body, true));
                      }}
                    >
                      Switch to LaTeX
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label="Heading"
                    disabled={busy}
                    onClick={() =>
                      mode === "latex"
                        ? format("\\section{", "}")
                        : format("## ")
                    }
                  >
                    <Heading2 size={17} />
                  </button>
                  <button
                    type="button"
                    aria-label="Bold"
                    disabled={busy}
                    onClick={() =>
                      mode === "latex"
                        ? format("\\textbf{", "}")
                        : format("**", "**")
                    }
                  >
                    <Bold size={17} />
                  </button>
                  <button
                    type="button"
                    aria-label="Italic"
                    disabled={busy}
                    onClick={() =>
                      mode === "latex"
                        ? format("\\textit{", "}")
                        : format("*", "*")
                    }
                  >
                    <Italic size={17} />
                  </button>
                  <button
                    type="button"
                    aria-label="Bullet list"
                    disabled={busy}
                    onClick={() =>
                      mode === "latex"
                        ? format(
                            "\\begin{itemize}\n\\item ",
                            "\n\\end{itemize}",
                          )
                        : format("- ")
                    }
                  >
                    <List size={17} />
                  </button>
                </div>
                <SourceEditor
                  value={body}
                  onChange={setBody}
                  inputRef={textarea}
                  onSelection={trackSelection}
                  disabled={busy}
                  latex={mode === "latex"}
                />
                <small>
                  {mode === "latex"
                    ? "Edit the full LaTeX document. \\papertitle uses the title above. Standard article, math, geometry, tables and hyperlinks are available; external files and package downloads are disabled."
                    : "Supports headings, paragraphs, bullet lists, **bold** and *italics*. Switch to LaTeX for equations and tables."}
                </small>
              </>
            )}
          </section>
          {(step === "commit" || showPreview) && (
            <section className="editor-preview">
              <div className="section-heading">
                <div>
                  <h3>Temporary PDF preview</h3>
                  <small>
                    {previewStatus({
                      compiling,
                      current: signature,
                      rendered: previewed,
                      failed: failedSignature,
                      hasPdf: !!pdf,
                    })}
                  </small>
                </div>
                <button
                  disabled={busy || compiling || !title.trim() || !body.trim()}
                  aria-label="Compile preview in PDF panel"
                  onClick={() => void makePreview().catch(() => {})}
                >
                  <Eye size={15} />
                  {compiling ? "Compiling…" : "Compile preview"}
                </button>
              </div>
              {compileError && (
                <div
                  className="banner error preview-compile-error"
                  role="alert"
                >
                  <strong>Preview not updated</strong>
                  <p>
                    {pdf
                      ? "The PDF below is the last successful preview, before your latest edits."
                      : "The PDF below is the published paper; your draft has not compiled."}{" "}
                    This draft cannot be committed until it compiles
                    successfully.
                  </p>
                  <details>
                    <summary>Compiler details</summary>
                    <pre>{compileError}</pre>
                  </details>
                </div>
              )}
              <div className="preview-follow-controls">
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={followEdits}
                    onChange={(e) => setFollowEdits(e.target.checked)}
                  />
                  Follow edited line
                </label>
                <button disabled={!editPage || !pdf} onClick={goToEdit}>
                  Go to current edit
                </button>
                {step === "edit" && (
                  <button
                    disabled={!viewedLine || !pdf}
                    onClick={findPageInSource}
                    title="Go to the first source line mapped to the PDF page you are viewing. Recompile after edits to refresh this mapping."
                  >
                    Find page in source
                  </button>
                )}
                <small>
                  {editPage && pdf
                    ? `${activeLine === 0 ? "Title" : `Source line ${activeLine}`} · page ${editPage}`
                    : previewed === signature && mode === "latex"
                      ? "Page mapping unavailable; use the page controls."
                      : "Compile the current draft to follow its edited line."}
                </small>
              </div>
              <p className="preview-draft-note">
                Temporary preview; nothing is added to a branch until you commit
                a successfully compiled draft.
              </p>
              {pdf ? (
                renderPdf(pdf, navigation, setViewedPage)
              ) : base.state.manuscript ? (
                renderPdf(
                  `/api/papers/${paperId}/artifacts/${base.state.manuscript.sha256}/`,
                )
              ) : (
                <p className="editor-placeholder">
                  Write your manuscript, then preview it here.
                </p>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
