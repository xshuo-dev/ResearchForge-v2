/**
 * P3 UI: the thesis studio panel (chapters, literature, evidence, export) and a PDF viewer.
 * 
 * The rich-text editor is Tiptap with a small schema, because a thesis body is prose with headings,
 * lists, quotes and emphasis - not raw HTML typed by hand. Whatever it produces is stored as the
 * chapter body, and the docx exporter flattens that HTML into paragraphs, so nothing is lost between
 * "what the author sees" and "what Word receives".
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";

import type { LiveClient } from "../../../contracts/ts/index";
import { useT } from "../lib/i18n";
import { loadPdfjs } from "../lib/pdfjs";
import { Button } from "./ui/Button";
import { Field, Input, Select } from "./ui/Form";
import { Tabs } from "./ui/Nav";

type Tab = "chapters" | "literature" | "evidence" | "proof" | "export";

const TABS: { id: Tab; label: string }[] = [
  { id: "chapters", label: "th.tabChapters" },
  { id: "literature", label: "th.tabLiterature" },
  { id: "evidence", label: "th.tabEvidence" },
  { id: "proof", label: "th.tabProof" },
  { id: "export", label: "th.tabExport" },
];

const DEGREES = [
  { id: "undergraduate", label: "th.ug" },
  { id: "postgraduate", label: "th.pg" },
];

/** The editor keeps plain text as the chapter body: the docx exporter and the numbering checker
 *  both work on text, and a WYSIWYG body that only exists as HTML would break both. */
function bodyToHtml(body: string): string {
  if (!body.trim()) return "";
  return body
    .split(/\n{2,}/)
    .map((block) => {
      const heading = /^(#{1,3})\s+(.*)$/.exec(block.trim());
      if (heading) {
        const level = heading[1].length;
        return `<h${level}>${escapeHtml(heading[2])}</h${level}>`;
      }
      if (/^[-*]\s+/m.test(block)) {
        const items = block
          .split(/\n/)
          .filter((line) => /^[-*]\s+/.test(line.trim()))
          .map((line) => `<li>${escapeHtml(line.replace(/^[-*]\s+/, ""))}</li>`)
          .join("");
        return `<ul>${items}</ul>`;
      }
      return `<p>${escapeHtml(block).replace(/\n/g, " ")}</p>`;
    })
    .join("");
}

function htmlToBody(html: string): string {
  const container = document.createElement("div");
  container.innerHTML = html;
  const blocks: string[] = [];
  container.querySelectorAll("h1,h2,h3,h4,p,li,blockquote,pre").forEach((node) => {
    const text = (node.textContent || "").trim();
    if (!text) return;
    const tag = node.tagName.toLowerCase();
    if (tag === "h1") blocks.push(`# ${text}`);
    else if (tag === "h2") blocks.push(`## ${text}`);
    else if (tag === "h3") blocks.push(`### ${text}`);
    else if (tag === "li") blocks.push(`- ${text}`);
    else blocks.push(text);
  });
  return blocks.join("\n\n");
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function ChapterEditor({
  body,
  onChange,
}: {
  body: string;
  onChange: (text: string) => void;
}) {
  const holder = useRef<HTMLDivElement | null>(null);
  const editor = useRef<Editor | null>(null);
  const silent = useRef(false);

  useEffect(() => {
    if (!holder.current) return;
    const instance = new Editor({
      element: holder.current,
      extensions: [StarterKit],
      content: bodyToHtml(body),
      editorProps: { attributes: { class: "tiptap-body" } },
      onUpdate: ({ editor: current }) => {
        if (silent.current) return;
        onChange(htmlToBody(current.getHTML()));
      },
    });
    editor.current = instance;
    return () => {
      instance.destroy();
      editor.current = null;
    };
    // the editor is created once; content updates flow through the effect below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const instance = editor.current;
    if (!instance) return;
    const current = htmlToBody(instance.getHTML());
    if (current === body) return;
    silent.current = true;
    instance.commands.setContent(bodyToHtml(body), false);
    silent.current = false;
  }, [body]);

  return <div className="tiptap-holder" ref={holder} />;
}

type Work = {
  title: string;
  authors: string[];
  year: number | null;
  doi: string;
  venue: string;
  url: string;
  verification?: string;
  verificationNote?: string;
  provenance?: { provider?: string; url?: string; elapsedMs?: number } | null;
};

type Claim = {
  claimId: string;
  text: string;
  status: string;
  sources: { locator: string; page?: number | null; quote?: string }[];
};

export function ThesisPanel({
  live,
  projectId: initialProjectId,
  onProjectChange,
  onClose,
}: {
  live: LiveClient;
  /** May be empty: the studio is reachable before any project exists (F2). */
  projectId: string;
  onProjectChange?: (projectId: string) => void;
  onClose: () => void;
}) {
  const t = useT();
  const [projectId, setProjectId] = useState(initialProjectId);
  const [projects, setProjects] = useState<Array<{ id: string; name: string }>>([]);
  const [newProjectName, setNewProjectName] = useState("");
  const [tab, setTab] = useState<Tab>("chapters");
  const [space, setSpace] = useState<any | null>(null);
  const [active, setActive] = useState<string>("ch_intro");
  const [draft, setDraft] = useState<string>("");
  const [degree, setDegree] = useState("undergraduate");
  const [title, setTitle] = useState(t("th.untitled"));
  const [notice, setNotice] = useState<{ tone: string; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("attention is all you need");
  const [provider, setProvider] = useState("crossref");
  const [works, setWorks] = useState<Work[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [claimText, setClaimText] = useState("");
  const [bibtex, setBibtex] = useState("");
  const [templatePath, setTemplatePath] = useState("");
  const [exported, setExported] = useState<any | null>(null);
  const [view, setView] = useState<"rich" | "markdown">("rich");
  const [aiReq, setAiReq] = useState("");
  const [aiInstruction, setAiInstruction] = useState("");
  const [aiUseLit, setAiUseLit] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [aiOutline, setAiOutline] = useState<any | null>(null);
  const [aiPreview, setAiPreview] = useState<any | null>(null);
  const [projectsError, setProjectsError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await live.listProjects();
        if (!cancelled) {
          setProjects(list.map((item: any) => ({ id: item.id, name: item.name })));
          setProjectsError(null);
        }
      } catch (cause) {
        if (!cancelled) setProjectsError(live.errorMessage(cause));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [live]);

  const pickProject = (next: string) => {
    setProjectId(next);
    setSpace(null);
    onProjectChange?.(next);
  };

  const createProject = () =>
    guard(async () => {
      const name = newProjectName.trim();
      if (!name) {
        setNotice({ tone: "bad", text: t("th.needName") });
        return;
      }
      const created = await live.createProject(name);
      setProjects((previous) => [...previous, { id: created.id, name: created.name }]);
      setNewProjectName("");
      pickProject(created.id);
      setNotice({ tone: "ok", text: t("th.created", { name: created.name }) });
    });



  const chapters = useMemo(() => (space?.chapters || []) as any[], [space]);
  const current = chapters.find((item) => item.chapterId === active) || chapters[0];

  const dirty = Boolean(space && current && draft !== (current.body || ""));

  // Escape closes the panel, but only after confirming unsaved chapter edits.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (dirty && !window.confirm(t("th.unsavedClose"))) return;
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, dirty]);

  useEffect(() => {
    if (current) setDraft(current.body || "");
  }, [current?.chapterId, current?.version]);

  async function guard(action: () => Promise<void>): Promise<void> {
    setBusy(true);
    setNotice(null);
    try {
      await action();
    } catch (error) {
      setNotice({ tone: "bad", text: live.errorMessage(error) });
    } finally {
      setBusy(false);
    }
  }

  const create = () =>
    guard(async () => {
      if (!projectId) {
        setNotice({ tone: "bad", text: t("th.needProject") });
        return;
      }
      const payload = await live.createThesis({ projectId, title, degree });
      setSpace(payload);
      setNotice({ tone: "ok", text: t("th.createdWs", { degree: degree === "undergraduate" ? t("th.degreeUg") : t("th.degreePg"), n: payload.chapters.length }) });
      setActive(payload.chapters[0]?.chapterId || "ch_intro");
    });

  const load = () =>
    guard(async () => {
      if (!projectId) {
        setNotice({ tone: "bad", text: t("th.needProject") });
        return;
      }
      const payload = await live.loadThesis(projectId);
      setSpace(payload);
      setActive(payload.chapters[0]?.chapterId || "ch_intro");
    });

  /**
   * A hand-off from another page (or a reopened panel) arrives with a project id.
   * Adopt it and load the workspace once, instead of asking the user to pick the
   * same project and press 载入 again.
   */
  const handoffRef = useRef<string | null>(null);
  useEffect(() => {
    if (!initialProjectId || handoffRef.current === initialProjectId) return;
    handoffRef.current = initialProjectId;
    setProjectId(initialProjectId);
    void guard(async () => {
      const payload = await live.loadThesis(initialProjectId);
      setSpace(payload);
      setActive(payload.chapters[0]?.chapterId || "ch_intro");
    });
    // guard/live are stable for the lifetime of the panel.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialProjectId]);

  const save = () =>
    guard(async () => {
      if (!current) return;
      const payload = await live.saveThesisChapter(projectId, current.chapterId, draft);
      setSpace((previous: any) => ({
        ...previous,
        chapters: previous.chapters.map((item: any) =>
          item.chapterId === current.chapterId ? { ...item, body: draft, version: payload.version } : item,
        ),
        numbering: payload.numbering,
      }));
      setNotice({ tone: "ok", text: t("th.saved", { title: current.title, version: payload.version }) });
    });

  const search = () =>
    guard(async () => {
      const payload = await live.thesisSearch(projectId, query, provider);
      setWorks(payload.works || []);
      setNotice({
        tone: "ok",
        text: t("th.searched", { n: payload.works?.length ?? 0, provider: payload.provider, merged: payload.dedup?.merged ?? 0 }),
      });
    });

  const importRecords = () =>
    guard(async () => {
      const payload = await live.thesisImportRecords(projectId, bibtex, "bibtex");
      setNotice({ tone: "ok", text: t("th.imported", { n: payload.imported }) });
      setBibtex("");
    });

  const addClaim = () =>
    guard(async () => {
      const payload = await live.thesisAddClaim(projectId, { text: claimText, sources: [] });
      setClaims((previous) => [...previous, payload]);
      setClaimText("");
      setNotice({ tone: "warn", text: t("th.registered", { status: payload.status === "unsupported" ? t("th.missingSource") : payload.status }) });
    });

  const runExport = () =>
    guard(async () => {
      const payload = await live.thesisExport(projectId, { stem: "thesis" });
      setExported(payload);
      setNotice({
        tone: payload.fallback ? "warn" : "ok",
        text: payload.fallback
          ? t("th.fallbackExport", { format: payload.format, error: payload.error })
          : t("th.exported", { format: payload.format, kb: (payload.bytes / 1024).toFixed(1) }),
      });
    });

  const applyTemplate = () =>
    guard(async () => {
      const payload = await live.thesisSetTemplate(projectId, templatePath.trim());
      setSpace((previous: any) => ({ ...previous, project: { ...previous.project, template: payload } }));
      setNotice({ tone: "ok", text: t("th.templateRead", { n: (payload.styleKeys || []).length, body: payload.bodyStyle || "—" }) });
    });

  const WRITE_MODES: { id: "draft" | "rewrite" | "expand" | "polish"; label: string }[] = [
    { id: "draft", label: "th.aiDraft" },
    { id: "rewrite", label: "th.aiRewrite" },
    { id: "expand", label: "th.aiExpand" },
    { id: "polish", label: "th.aiPolish" },
  ];
  const modeLabel = (mode: string) => WRITE_MODES.find((item) => item.id === mode)?.label || mode;

  const runOutline = () =>
    guard(async () => {
      if (!projectId) {
        setNotice({ tone: "bad", text: t("th.needWs") });
        return;
      }
      setAiError(null);
      setAiOutline(null);
      if (!aiReq.trim()) {
        setNotice({ tone: "bad", text: t("th.needRequirements") });
        return;
      }
      try {
        const payload = await live.thesisOutline(projectId, aiReq);
        setAiOutline(payload);
        setNotice({ tone: "ok", text: t("th.outlineDone", { model: payload.model, tokens: payload.totalTokens }) });
      } catch (error) {
        setAiError(live.errorMessage(error));
      }
    });

  const runWrite = (mode: "draft" | "rewrite" | "expand" | "polish") =>
    guard(async () => {
      if (!current) {
        setNotice({ tone: "bad", text: t("th.needChapter") });
        return;
      }
      setAiError(null);
      setAiPreview(null);
      if (!aiReq.trim()) {
        setNotice({ tone: "bad", text: t("th.needRequirements") });
        return;
      }
      try {
        const payload = await live.thesisWriteChapter(projectId, current.chapterId, {
          requirement: aiReq,
          mode,
          instruction: aiInstruction,
          useLiterature: aiUseLit,
          save: false,
        });
        setAiPreview(payload);
        setNotice({
          tone: "ok",
          text: t("th.aiDone", { mode: t(modeLabel(mode)), model: payload.model, tokens: payload.totalTokens }),
        });
      } catch (error) {
        setAiError(live.errorMessage(error));
      }
    });

  const adoptAi = () =>
    guard(async () => {
      if (!current || !aiPreview) return;
      const payload = await live.saveThesisChapter(projectId, current.chapterId, aiPreview.text);
      setDraft(aiPreview.text);
      setSpace((previous: any) => ({
        ...previous,
        chapters: previous.chapters.map((item: any) =>
          item.chapterId === current.chapterId ? { ...item, body: aiPreview.text, version: payload.version } : item,
        ),
      }));
      setNotice({ tone: "ok", text: t("th.adopted", { title: current.title, version: payload.version }) });
    });

  return (
    <div className="thesis-overlay" role="dialog" aria-modal="true" aria-label={t("th.overlayAria")}>
      <header className="thesis-head">
        <div>
          <strong>{t("th.overlayAria")}</strong>
          <span className="thesis-sub">
            {space ? t("th.panelSubtitle", { title: space.project.title, degree: space.project.degreeLabel, n: space.words?.chapters ?? chapters.length }) : t("th.noWsLoaded")}
          </span>
        </div>
        <div className="thesis-actions">
          <Button size="sm" variant="secondary" onClick={load} disabled={busy || !projectId}>{t("th.load")}</Button>
          <Button size="sm" variant="secondary" onClick={create} disabled={busy}>{t("th.createWs")}</Button>
          <Button size="sm" variant="secondary" onClick={onClose} disabled={busy}>{t("th.close")}</Button>
        </div>
      </header>

      {!space && (
        <div className="thesis-setup">
          <Field label={t("th.project")}>
            <Select
              value={projectId}
              onChange={(event) => pickProject(event.target.value)}
              options={[
                { value: "", label: t("th.noProject") },
                ...projects.map((item) => ({ value: item.id, label: item.name })),
              ]}
            />
          </Field>
          {projectsError && <p className="thesis-hint thesis-ai-error">{projectsError}</p>}
          <Field label={t("th.newProject")}>
            <span className="thesis-newproject">
              <Input
                value={newProjectName}
                placeholder={t("th.newProjectPlaceholder")}
                onChange={(event) => setNewProjectName(event.target.value)}
              />
              <Button size="sm" variant="secondary" onClick={createProject} disabled={busy}>{t("th.newProject")}</Button>
            </span>
          </Field>
          <Field label={t("th.titleLabel")}>
            <Input value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          <Field label={t("th.degree")}>
            <Select
              value={degree}
              onChange={(event) => setDegree(event.target.value)}
              options={DEGREES.map((item) => ({ value: item.id, label: t(item.label) }))}
            />
          </Field>
          <p className="thesis-hint">{t("th.newHint")}</p>
        </div>
      )}

      {!space && !projectId && (
        <p className="thesis-hint">
          {t("th.noNeedLocal")}
        </p>
      )}


      {space && (
        <>
          <Tabs
            items={TABS.map((item) => ({ id: item.id, label: t(item.label) }))}
            value={tab}
            onChange={(next) => setTab(next as Tab)}
          />
          <span className="thesis-stat">{t("th.words", { n: space.words?.total ?? 0 })}</span>

          {tab === "chapters" && (
            <div className="thesis-grid">
              <aside className="thesis-chapters">
                {chapters.map((item) => (
                  <button
                    key={item.chapterId}
                    className={`thesis-chapter${item.chapterId === current?.chapterId ? " active" : ""}`}
                    onClick={() => setActive(item.chapterId)}
                  >
                    <span>{item.title}</span>
                    <em>v{item.version}</em>
                  </button>
                ))}
              </aside>
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>{current?.title}</strong>
                  <div>
                    <Button size="sm" variant="secondary" onClick={() => setView(view === "rich" ? "markdown" : "rich")}>
                      {view === "rich" ? t("th.viewMd") : t("th.wysiwyg")}
                    </Button>
                    <Button size="sm" variant="primary" onClick={save} disabled={busy || !current}>{t("th.save")}</Button>
                  </div>
                </div>
                {view === "rich" ? (
                  <ChapterEditor body={draft} onChange={setDraft} />
                ) : (
                  <textarea
                    className="thesis-plain"
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                  />
                )}
                <p className="thesis-hint">
                  {t("th.richHint")}
                </p>
                <div className="thesis-ai">
                  <div className="thesis-toolbar">
                    <strong>{t("th.aiTitle")}</strong>
                    <Button size="sm" variant="secondary" onClick={runOutline} disabled={busy || !projectId}>{t("th.genOutline")}</Button>
                  </div>
                  <div className="thesis-row">
                    <input
                      className="thesis-plain small"
                      value={aiReq}
                      placeholder={t("th.reqPlaceholder")}
                      onChange={(event) => setAiReq(event.target.value)}
                    />
                  </div>
                  <div className="thesis-row">
                    <input
                      value={aiInstruction}
                      placeholder={t("th.extraPlaceholder")}
                      onChange={(event) => setAiInstruction(event.target.value)}
                    />
                  </div>
                  <div className="thesis-row">
                    <label className="thesis-meta">
                      <input type="checkbox" checked={aiUseLit} onChange={(event) => setAiUseLit(event.target.checked)} />
                      {t("th.useLiterature")}
                    </label>
                  </div>
                  <div className="thesis-row">
                    {WRITE_MODES.map((item) => (
                      <Button
                        key={item.id}
                        size="sm"
                        variant="secondary"
                        onClick={() => runWrite(item.id)}
                        disabled={busy || !current}
                      >
                        {t(item.label)}
                      </Button>
                    ))}
                  </div>
                  {aiError && <p className="thesis-hint thesis-ai-error">{aiError}</p>}
                  {aiOutline && (
                    <div className="thesis-ai-block">
                      <div className="thesis-meta">{t("th.outlineMeta", { model: aiOutline.model, tokens: aiOutline.totalTokens })}</div>
                      <pre className="thesis-plain small">{aiOutline.text}</pre>
                    </div>
                  )}
                  {aiPreview && (
                    <div className="thesis-ai-block">
                      <div className="thesis-toolbar">
                        <span className="thesis-meta">
                          {t("th.previewMeta", { mode: t(modeLabel(aiPreview.mode)), model: aiPreview.model, tokens: aiPreview.totalTokens })}
                        </span>
                        <Button size="sm" variant="primary" onClick={adoptAi} disabled={busy}>
                          {t("th.adopt")}
                        </Button>
                      </div>
                      <pre className="thesis-plain small">{aiPreview.text}</pre>
                    </div>
                  )}
                  <p className="thesis-hint">
                    {t("th.aiNote")}
                  </p>
                </div>
              </section>
            </div>
          )}

          {tab === "literature" && (
            <div className="thesis-grid wide">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>{t("th.searchTitle")}</strong>
                </div>
                <div className="thesis-row">
                  <select value={provider} onChange={(event) => setProvider(event.target.value)}>
                    <option value="crossref">Crossref</option>
                    <option value="openalex">OpenAlex</option>
                    <option value="arxiv">arXiv</option>
                  </select>
                  <input value={query} onChange={(event) => setQuery(event.target.value)} />
                  <Button size="sm" variant="primary" onClick={search} disabled={busy}>{t("th.search")}</Button>
                </div>
                <ul className="thesis-works">
                  {works.map((work) => (
                    <li key={`${work.doi}-${work.title}`}>
                      <strong>{work.title}</strong>
                      <span className="thesis-meta">
                        {(work.authors || []).slice(0, 3).join(", ")} · {work.year ?? "n.d."} · {work.venue || "—"}
                      </span>
                      <em className={`pill ${work.verification === "verified" ? "ok" : work.verification === "mismatch" ? "bad" : ""}`}>
                        {work.verification || "unverified"}
                      </em>
                      {work.provenance?.url && <span className="thesis-prov">{work.provenance.provider} · {work.provenance.elapsedMs}ms</span>}
                    </li>
                  ))}
                </ul>
              </section>
              <aside className="thesis-side">
                <strong>{t("th.importTitle")}</strong>
                <textarea
                  className="thesis-plain small"
                  placeholder="@article{key, title={...}}"
                  value={bibtex}
                  onChange={(event) => setBibtex(event.target.value)}
                />
                <Button size="sm" variant="secondary" onClick={importRecords} disabled={busy || !bibtex.trim()}>{t("th.importBibtex")}</Button>
              </aside>
            </div>
          )}

          {tab === "evidence" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>{t("th.claimsTitle")}</strong>
                  <span className="thesis-meta">{t("th.claimsStatus")}</span>
                </div>
                <div className="thesis-row">
                  <input placeholder={t("th.claimPlaceholder")} value={claimText} onChange={(event) => setClaimText(event.target.value)} />
                  <Button size="sm" variant="secondary" onClick={addClaim} disabled={busy || claimText.trim().length < 8}>{t("th.register")}</Button>
                </div>
                <ul className="thesis-claims">
                  {claims.map((claim) => (
                    <li key={claim.claimId}>
                      <em className={`pill ${claim.status === "supported" ? "ok" : claim.status === "unsupported" ? "bad" : "warn"}`}>
                        {claim.status}
                      </em>
                      <span>{claim.text}</span>
                    </li>
                  ))}
                  {!claims.length && <li className="thesis-meta">{t("th.noClaims")}</li>}
                </ul>
              </section>
            </div>
          )}

          {tab === "proof" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>{t("th.crossRef")}</strong>
                  <span className="thesis-meta">{space.numbering?.ok ? t("th.refsOk") : t("th.refsProblems", { n: space.numbering?.problems?.length ?? 0 })}</span>
                </div>
                <ul className="thesis-problems">
                  {(space.numbering?.problems || []).map((problem: any, index: number) => (
                    <li key={`${problem.kind}-${problem.target}-${index}`}>
                      <em className="pill bad">{problem.kind}</em>
                      <span>{problem.target}：{problem.reason}</span>
                      <Button size="sm" variant="secondary" onClick={() => { setTab("chapters"); setActive(problem.chapter); }}>
                        {t("th.jumpTo", { chapter: problem.chapter })}
                      </Button>
                    </li>
                  ))}
                  {!(space.numbering?.problems || []).length && <li className="thesis-meta">{t("th.noBadRefs")}</li>}
                </ul>
                <div className="thesis-toolbar"><strong>{t("th.integrity")}</strong></div>
                <ul className="thesis-problems">
                  {(space.integrity?.flags || []).map((flag: any, index: number) => (
                    <li key={`${flag.kind}-${index}`}>
                      <em className={`pill ${flag.severity === "high" ? "bad" : "warn"}`}>{flag.kind}</em>
                      <span>{flag.detail}</span>
                    </li>
                  ))}
                  {!(space.integrity?.flags || []).length && <li className="thesis-meta">{t("th.noFlags")}</li>}
                </ul>
              </section>
            </div>
          )}

          {tab === "export" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>{t("th.templateTitle")}</strong>
                </div>
                <div className="thesis-row">
                  <input placeholder={t("th.templatePlaceholder")} value={templatePath} onChange={(event) => setTemplatePath(event.target.value)} />
                  <Button size="sm" variant="secondary" onClick={applyTemplate} disabled={busy || !templatePath.trim()}>{t("th.readTemplate")}</Button>
                </div>
                <p className="thesis-hint">
                  {space.project?.template?.sha256
                    ? t("th.templateSet", { sha: String(space.project.template.sha256).slice(0, 12), body: space.project.template.bodyStyle || "—" })
                    : t("th.templateNone")}
                </p>
                <Button size="sm" variant="primary" onClick={runExport} disabled={busy}>{t("th.genWord")}</Button>
                {exported && (
                  <div className="thesis-export">
                    <div><strong>{exported.format}</strong> · {(exported.bytes / 1024).toFixed(1)} KB · {exported.fallback ? t("th.fallbackLabel") : t("th.nativeDocx")}</div>
                    <div className="thesis-meta">{exported.path}</div>
                    <div className="thesis-meta">sha256 {exported.sha256OnDisk}</div>
                    {exported.error && <div className="thesis-meta">{t("th.exportError", { error: exported.error })}</div>}
                  </div>
                )}
              </section>
            </div>
          )}
        </>
      )}

      {notice && <div className={`thesis-notice ${notice.tone}`}>{notice.text}</div>}
    </div>
  );
}

/** A page-by-page PDF viewer: the anchors come from the backend parser, so "跳转到第 N 页" goes to
 *  a page that really contains the paragraph instead of guessing. */
export function PdfViewer({
  source,
  anchors,
  onClose,
}: {
  source: string;
  anchors: { page: number; text: string }[];
  onClose: () => void;
}) {
  const canvasHost = useRef<HTMLDivElement | null>(null);
  const t = useT();
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const pdfjs = await loadPdfjs();
        const document_ = await pdfjs.getDocument({ url: source, isEvalSupported: false }).promise;
        if (cancelled) return;
        setPages(document_.numPages);
        const target = await document_.getPage(page);
        const viewport = target.getViewport({ scale: 1.4 });
        const host = canvasHost.current;
        if (!host) return;
        host.innerHTML = "";
        const canvas = window.document.createElement("canvas");
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        host.appendChild(canvas);
        const context = canvas.getContext("2d");
        if (!context) throw new Error("no 2d context");
        await target.render({ canvasContext: context, viewport }).promise;
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [source, page]);

  return (
    <div className="pdf-anchor-view">
      <header>
        <strong>{t("th.pdfTitle")}</strong>
        <span className="thesis-meta">{t("th.pdfPage", { page, total: pages || "?" })}</span>
        <Button size="sm" variant="secondary" onClick={onClose}>{t("th.close")}</Button>
      </header>
      {error && <p className="thesis-notice bad">{t("th.renderFailed", { error })}</p>}
      <div className="pdf-anchor-body">
        <ol className="pdf-anchors">
          {anchors.map((anchor, index) => (
            <li key={`${anchor.page}-${index}`}>
              <Button size="sm" variant="secondary" onClick={() => setPage(anchor.page)}>{t("th.pageJump", { page: anchor.page })}</Button>
              <span>{anchor.text}</span>
            </li>
          ))}
          {!anchors.length && <li className="thesis-meta">{t("th.noAnchors")}</li>}
        </ol>
        <div className="pdf-canvas" ref={canvasHost} />
      </div>
    </div>
  );
}

