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
import { Button } from "./ui/Button";

type Tab = "chapters" | "literature" | "evidence" | "proof" | "export";

const TABS: { id: Tab; label: string }[] = [
  { id: "chapters", label: "章节" },
  { id: "literature", label: "文献" },
  { id: "evidence", label: "证据" },
  { id: "proof", label: "校对" },
  { id: "export", label: "导出" },
];

const DEGREES = [
  { id: "undergraduate", label: "本科毕业设计" },
  { id: "postgraduate", label: "硕士学位论文" },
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
  const [projectId, setProjectId] = useState(initialProjectId);
  const [projects, setProjects] = useState<Array<{ id: string; name: string }>>([]);
  const [newProjectName, setNewProjectName] = useState("");
  const [tab, setTab] = useState<Tab>("chapters");
  const [space, setSpace] = useState<any | null>(null);
  const [active, setActive] = useState<string>("ch_intro");
  const [draft, setDraft] = useState<string>("");
  const [degree, setDegree] = useState("undergraduate");
  const [title, setTitle] = useState("未命名论文");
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
        setNotice({ tone: "bad", text: "请先给项目起个名字。" });
        return;
      }
      const created = await live.createProject(name);
      setProjects((previous) => [...previous, { id: created.id, name: created.name }]);
      setNewProjectName("");
      pickProject(created.id);
      setNotice({ tone: "ok", text: `已创建项目 ${created.name}` });
    });



  const chapters = useMemo(() => (space?.chapters || []) as any[], [space]);
  const current = chapters.find((item) => item.chapterId === active) || chapters[0];

  const dirty = Boolean(space && current && draft !== (current.body || ""));

  // Escape closes the panel, but only after confirming unsaved chapter edits.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (dirty && !window.confirm("当前章节有未保存的修改，确定要关闭吗？")) return;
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
        setNotice({ tone: "bad", text: "先选择一个项目，或现场新建一个。" });
        return;
      }
      const payload = await live.createThesis({ projectId, title, degree });
      setSpace(payload);
      setNotice({ tone: "ok", text: `已创建${degree === "undergraduate" ? "本科" : "硕士"}工作区：${payload.chapters.length} 章` });
      setActive(payload.chapters[0]?.chapterId || "ch_intro");
    });

  const load = () =>
    guard(async () => {
      if (!projectId) {
        setNotice({ tone: "bad", text: "先选择一个项目，或现场新建一个。" });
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
      setNotice({ tone: "ok", text: `已保存 ${current.title}（版本 ${payload.version}）` });
    });

  const search = () =>
    guard(async () => {
      const payload = await live.thesisSearch(projectId, query, provider);
      setWorks(payload.works || []);
      setNotice({
        tone: "ok",
        text: `检索到 ${payload.works?.length ?? 0} 条（${payload.provider}，去重合并 ${payload.dedup?.merged ?? 0} 条）`,
      });
    });

  const importRecords = () =>
    guard(async () => {
      const payload = await live.thesisImportRecords(projectId, bibtex, "bibtex");
      setNotice({ tone: "ok", text: `已导入 ${payload.imported} 条文献` });
      setBibtex("");
    });

  const addClaim = () =>
    guard(async () => {
      const payload = await live.thesisAddClaim(projectId, { text: claimText, sources: [] });
      setClaims((previous) => [...previous, payload]);
      setClaimText("");
      setNotice({ tone: "warn", text: `已登记，状态：${payload.status === "unsupported" ? "缺少来源" : payload.status}` });
    });

  const runExport = () =>
    guard(async () => {
      const payload = await live.thesisExport(projectId, { stem: "thesis" });
      setExported(payload);
      setNotice({
        tone: payload.fallback ? "warn" : "ok",
        text: payload.fallback
          ? `已降级导出 ${payload.format}：${payload.error}`
          : `已生成 ${payload.format}（${(payload.bytes / 1024).toFixed(1)} KB）`,
      });
    });

  const applyTemplate = () =>
    guard(async () => {
      const payload = await live.thesisSetTemplate(projectId, templatePath.trim());
      setSpace((previous: any) => ({ ...previous, project: { ...previous.project, template: payload } }));
      setNotice({ tone: "ok", text: `已读取模板样式：${(payload.styleKeys || []).length} 个样式，正文 ${payload.bodyStyle || "—"}` });
    });

  const WRITE_MODES: { id: "draft" | "rewrite" | "expand" | "polish"; label: string }[] = [
    { id: "draft", label: "生成初稿" },
    { id: "rewrite", label: "改写" },
    { id: "expand", label: "扩写" },
    { id: "polish", label: "润色" },
  ];
  const modeLabel = (mode: string) => WRITE_MODES.find((item) => item.id === mode)?.label || mode;

  const runOutline = () =>
    guard(async () => {
      if (!projectId) {
        setNotice({ tone: "bad", text: "先选择项目或新建工作区。" });
        return;
      }
      setAiError(null);
      setAiOutline(null);
      if (!aiReq.trim()) {
        setNotice({ tone: "bad", text: "请先填写写作要求。" });
        return;
      }
      try {
        const payload = await live.thesisOutline(projectId, aiReq);
        setAiOutline(payload);
        setNotice({ tone: "ok", text: `大纲已生成（${payload.model}，${payload.totalTokens} tokens），并保存为大纲文档。` });
      } catch (error) {
        setAiError(live.errorMessage(error));
      }
    });

  const runWrite = (mode: "draft" | "rewrite" | "expand" | "polish") =>
    guard(async () => {
      if (!current) {
        setNotice({ tone: "bad", text: "先选择一个章节。" });
        return;
      }
      setAiError(null);
      setAiPreview(null);
      if (!aiReq.trim()) {
        setNotice({ tone: "bad", text: "请先填写写作要求。" });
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
          text: `${modeLabel(mode)}完成（${payload.model}，${payload.totalTokens} tokens）。确认后可覆盖当前章节。`,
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
      setNotice({ tone: "ok", text: `已采纳 AI 内容到《${current.title}》（v${payload.version}）。` });
    });

  return (
    <div className="thesis-overlay" role="dialog" aria-modal="true" aria-label="论文工作室">
      <header className="thesis-head">
        <div>
          <strong>论文工作室</strong>
          <span className="thesis-sub">
            {space ? `${space.project.title} · ${space.project.degreeLabel} · ${space.words?.chapters ?? chapters.length} 章` : "尚未载入工作区"}
          </span>
        </div>
        <div className="thesis-actions">
          <Button size="sm" variant="secondary" onClick={load} disabled={busy || !projectId}>载入</Button>
          <Button size="sm" variant="secondary" onClick={create} disabled={busy}>新建工作区</Button>
          <Button size="sm" variant="secondary" onClick={onClose} disabled={busy}>关闭</Button>
        </div>
      </header>

      {!space && (
        <div className="thesis-setup">
          <label>
            项目
            <select value={projectId} onChange={(event) => pickProject(event.target.value)}>
              <option value="">（未选择）</option>
              {projects.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          {projectsError && <p className="thesis-hint thesis-ai-error">{projectsError}</p>}
          <label>
            新建项目
            <span className="thesis-newproject">
              <input
                value={newProjectName}
                placeholder="例如：注意力机制小样本复现"
                onChange={(event) => setNewProjectName(event.target.value)}
              />
              <Button size="sm" variant="secondary" onClick={createProject} disabled={busy}>新建项目</Button>
            </span>
          </label>
          <label>标题<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
          <label>
            学位
            <select value={degree} onChange={(event) => setDegree(event.target.value)}>
              {DEGREES.map((item) => (
                <option key={item.id} value={item.id}>{item.label}</option>
              ))}
            </select>
          </label>
          <p className="thesis-hint">新建后章节骨架来自 v6 规划：本科 10 章、硕士 11 章，切换学位时正文保留并报告丢弃章节。</p>
        </div>
      )}

      {!space && !projectId && (
        <p className="thesis-hint">
          论文工作区不再需要先在「本地执行」里选项目：在上面挑一个项目，或现场新建一个。
        </p>
      )}


      {space && (
        <>
          <nav className="thesis-tabs">
            {TABS.map((item) => (
              <button
                key={item.id}
                className={`tab${tab === item.id ? " active" : ""}`}
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
            <span className="thesis-stat">字数 {space.words?.total ?? 0}</span>
          </nav>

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
                      {view === "rich" ? "查看 Markdown" : "所见即所得"}
                    </Button>
                    <Button size="sm" variant="primary" onClick={save} disabled={busy || !current}>保存</Button>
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
                  章节以纯文本保存，Word 导出与交叉引用检查都基于同一份文本；行内“图 1: 说明”是图注。
                </p>
                <div className="thesis-ai">
                  <div className="thesis-toolbar">
                    <strong>AI 写作（DeepSeek）</strong>
                    <Button size="sm" variant="secondary" onClick={runOutline} disabled={busy || !projectId}>生成大纲</Button>
                  </div>
                  <div className="thesis-row">
                    <input
                      className="thesis-plain small"
                      value={aiReq}
                      placeholder="写作要求，例如：结合注意力机制，写本章研究背景"
                      onChange={(event) => setAiReq(event.target.value)}
                    />
                  </div>
                  <div className="thesis-row">
                    <input
                      value={aiInstruction}
                      placeholder="附加指令（改写/扩写/润色时生效），例如：更偏理论推导"
                      onChange={(event) => setAiInstruction(event.target.value)}
                    />
                  </div>
                  <div className="thesis-row">
                    <label className="thesis-meta">
                      <input type="checkbox" checked={aiUseLit} onChange={(event) => setAiUseLit(event.target.checked)} />
                      使用已保存文献辅助写作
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
                        {item.label}
                      </Button>
                    ))}
                  </div>
                  {aiError && <p className="thesis-hint thesis-ai-error">{aiError}</p>}
                  {aiOutline && (
                    <div className="thesis-ai-block">
                      <div className="thesis-meta">大纲 · {aiOutline.model} · {aiOutline.totalTokens} tokens</div>
                      <pre className="thesis-plain small">{aiOutline.text}</pre>
                    </div>
                  )}
                  {aiPreview && (
                    <div className="thesis-ai-block">
                      <div className="thesis-toolbar">
                        <span className="thesis-meta">
                          {modeLabel(aiPreview.mode)} · {aiPreview.model} · {aiPreview.totalTokens} tokens · 尚未保存
                        </span>
                        <Button size="sm" variant="primary" onClick={adoptAi} disabled={busy}>
                          采纳并保存
                        </Button>
                      </div>
                      <pre className="thesis-plain small">{aiPreview.text}</pre>
                    </div>
                  )}
                  <p className="thesis-hint">
                    AI 写作复用共享的 DeepSeek Provider；生成结果先预览，点击“采纳并保存”才会覆盖章节正文。
                  </p>
                </div>
              </section>
            </div>
          )}

          {tab === "literature" && (
            <div className="thesis-grid wide">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>文献检索（真实 API）</strong>
                </div>
                <div className="thesis-row">
                  <select value={provider} onChange={(event) => setProvider(event.target.value)}>
                    <option value="crossref">Crossref</option>
                    <option value="openalex">OpenAlex</option>
                    <option value="arxiv">arXiv</option>
                  </select>
                  <input value={query} onChange={(event) => setQuery(event.target.value)} />
                  <Button size="sm" variant="primary" onClick={search} disabled={busy}>检索</Button>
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
                <strong>导入文献</strong>
                <textarea
                  className="thesis-plain small"
                  placeholder="@article{key, title={...}}"
                  value={bibtex}
                  onChange={(event) => setBibtex(event.target.value)}
                />
                <Button size="sm" variant="secondary" onClick={importRecords} disabled={busy || !bibtex.trim()}>导入 BibTeX</Button>
              </aside>
            </div>
          )}

          {tab === "evidence" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>证据账本</strong>
                  <span className="thesis-meta">状态：supported / partial / unsupported / simulated</span>
                </div>
                <div className="thesis-row">
                  <input placeholder="登记一条断言（无来源会被标为 unsupported）" value={claimText} onChange={(event) => setClaimText(event.target.value)} />
                  <Button size="sm" variant="secondary" onClick={addClaim} disabled={busy || claimText.trim().length < 8}>登记</Button>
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
                  {!claims.length && <li className="thesis-meta">本工作区还没有登记断言</li>}
                </ul>
              </section>
            </div>
          )}

          {tab === "proof" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>交叉引用与完整性检查</strong>
                  <span className="thesis-meta">{space.numbering?.ok ? "引用全部可解析" : `${space.numbering?.problems?.length ?? 0} 处引用无法解析`}</span>
                </div>
                <ul className="thesis-problems">
                  {(space.numbering?.problems || []).map((problem: any, index: number) => (
                    <li key={`${problem.kind}-${problem.target}-${index}`}>
                      <em className="pill bad">{problem.kind}</em>
                      <span>{problem.target}：{problem.reason}</span>
                      <Button size="sm" variant="secondary" onClick={() => { setTab("chapters"); setActive(problem.chapter); }}>
                        跳到 {problem.chapter}
                      </Button>
                    </li>
                  ))}
                  {!(space.numbering?.problems || []).length && <li className="thesis-meta">未发现失效引用</li>}
                </ul>
                <div className="thesis-toolbar"><strong>学术诚信标记</strong></div>
                <ul className="thesis-problems">
                  {(space.integrity?.flags || []).map((flag: any, index: number) => (
                    <li key={`${flag.kind}-${index}`}>
                      <em className={`pill ${flag.severity === "high" ? "bad" : "warn"}`}>{flag.kind}</em>
                      <span>{flag.detail}</span>
                    </li>
                  ))}
                  {!(space.integrity?.flags || []).length && <li className="thesis-meta">未发现需要标记的问题</li>}
                </ul>
              </section>
            </div>
          )}

          {tab === "export" && (
            <div className="thesis-grid single">
              <section className="thesis-body">
                <div className="thesis-toolbar">
                  <strong>学校模板与 Word 导出</strong>
                </div>
                <div className="thesis-row">
                  <input placeholder="学校 .docx 模板的绝对路径" value={templatePath} onChange={(event) => setTemplatePath(event.target.value)} />
                  <Button size="sm" variant="secondary" onClick={applyTemplate} disabled={busy || !templatePath.trim()}>读取模板</Button>
                </div>
                <p className="thesis-hint">
                  {space.project?.template?.sha256
                    ? `当前模板 ${String(space.project.template.sha256).slice(0, 12)}…，正文样式 ${space.project.template.bodyStyle || "—"}`
                    : "尚未设置学校模板：将使用默认页面与标题样式"}
                </p>
                <Button size="sm" variant="primary" onClick={runExport} disabled={busy}>生成 Word 文档</Button>
                {exported && (
                  <div className="thesis-export">
                    <div><strong>{exported.format}</strong> · {(exported.bytes / 1024).toFixed(1)} KB · {exported.fallback ? "降级导出" : "原生 docx"}</div>
                    <div className="thesis-meta">{exported.path}</div>
                    <div className="thesis-meta">sha256 {exported.sha256OnDisk}</div>
                    {exported.error && <div className="thesis-meta">失败原因：{exported.error}</div>}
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
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        const document_ = await pdfjs.getDocument({ url: source }).promise;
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
        <strong>PDF 原文</strong>
        <span className="thesis-meta">第 {page} / {pages || "?"} 页</span>
        <Button size="sm" variant="secondary" onClick={onClose}>关闭</Button>
      </header>
      {error && <p className="thesis-notice bad">渲染失败：{error}</p>}
      <div className="pdf-anchor-body">
        <ol className="pdf-anchors">
          {anchors.map((anchor, index) => (
            <li key={`${anchor.page}-${index}`}>
              <Button size="sm" variant="secondary" onClick={() => setPage(anchor.page)}>第 {anchor.page} 页</Button>
              <span>{anchor.text}</span>
            </li>
          ))}
          {!anchors.length && <li className="thesis-meta">该 PDF 没有可定位的段落</li>}
        </ol>
        <div className="pdf-canvas" ref={canvasHost} />
      </div>
    </div>
  );
}

