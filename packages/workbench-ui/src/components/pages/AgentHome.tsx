import { useEffect, useMemo, useState } from "react";

import type { AgentDefinition, Conversation, LiveTaskInfo, ProjectInfo } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { writeAgentDraft, type AgentDraft } from "../../lib/agentDraft";
import { Icon, type IconName } from "../../lib/icons";
import { formatClock } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { PageBody } from "./Page";
import { DataCard, EmptyState, StatusBadge, type BadgeTone } from "../ui/Data";
import { Button } from "../ui/Button";
import { Select } from "../ui/Form";
import { AttachProject } from "../ui/AttachProject";

const QUICK_ENTRIES: { key: string; icon: IconName; path: string }[] = [
  { key: "home.quick.literature", icon: "literature", path: "/literature" },
  { key: "home.quick.thesis", icon: "thesis", path: "/thesis" },
  { key: "home.quick.evidence", icon: "evidence", path: "/evidence" },
  { key: "home.quick.gate", icon: "shield", path: "/quality" },
];

const EXAMPLE_GOAL_KEYS = ["conv.exampleGoal1", "conv.exampleGoal2", "conv.exampleGoal3"];

const TASK_TONE: Record<string, BadgeTone> = {
  contributed: "ok",
  completed: "ok",
  running: "info",
  paused: "warn",
  waiting: "warn",
  failed: "bad",
  cancelled: "mute",
};

export default function AgentHome() {
  const { live, navigate, notify, currentProject, setCurrentProject } = useWorkbench();
  const t = useT();

  const [goal, setGoal] = useState("");
  const [projectId, setProjectId] = useState(currentProject?.id ?? "");
  const [agentId, setAgentId] = useState("");

  const projects = useAsync(
    async () => (live ? await live.listProjects() : []),
    [Boolean(live)],
  );
  const agents = useAsync(
    async () => (live ? await live.listAgents() : []),
    [Boolean(live)],
  );
  const tasks = useAsync(
    async () => (live ? await live.listTasks() : []),
    [Boolean(live)],
  );
  const conversations = useAsync(
    async () => (live ? await live.listConversations() : []),
    [Boolean(live)],
  );

  useEffect(() => {
    if (currentProject?.id) setProjectId(currentProject.id);
  }, [currentProject?.id]);

  const projectOptions = useMemo(
    () => (projects.data ?? []).map((item: ProjectInfo) => ({ value: item.id, label: item.name })),
    [projects.data],
  );
  const agentOptions = useMemo(
    () => [
      { value: "", label: t("home.agentAuto") },
      ...(agents.data ?? []).map((item: AgentDefinition) => ({ value: item.id, label: item.name })),
    ],
    [agents.data, t],
  );
  const provider = useAsync(
    async () => (live ? await live.getProviderStatus() : null),
    [Boolean(live)],
  );

  const recentTasks = (tasks.data ?? []).slice(0, 5);
  const recentChats = (conversations.data ?? [])
    .slice()
    .sort((a: Conversation, b: Conversation) => (a.updatedAt < b.updatedAt ? 1 : -1))
    .slice(0, 5);

  const pickProject = (next: string) => {
    setProjectId(next);
    const project = (projects.data ?? []).find((item) => item.id === next) ?? null;
    setCurrentProject(project);
  };

  const start = () => {
    const text = goal.trim();
    if (!text) {
      notify({ tone: "warn", title: t("home.needGoal") });
      return;
    }
    const draft: AgentDraft = { goal: text, projectId, agentId };
    writeAgentDraft(draft);
    navigate("/conversation");
  };

  return (
    <>
      <PageBody padded={false}>
        <div className="rf-sci-home">
          <header className="rf-sci-commandbar">
            <div className="rf-sci-command-title">
              <span className="rf-sci-mark"><Icon name="spark" size={18} /></span>
              <div>
                <strong>{t("home.title")}</strong>
                <span>{t("home.subtitle")}</span>
              </div>
            </div>
            <div className="rf-sci-command-actions">
              <span className="rf-sci-chip">{t("home.project")} · {projectOptions.length}</span>
              <button type="button" className="rf-sci-model" onClick={() => navigate("/models")}>
                <Icon name="chip" size={15} />
                <span>{provider.data?.model || t("home.modelUnknown")}</span>
              </button>
              <Button variant="primary" icon="spark" onClick={start} disabled={!goal.trim()}>
                {t("home.start")}
              </Button>
            </div>
          </header>

          <div className="rf-sci-grid">
            <aside className="rf-sci-sources">
              <DataCard title="研究库" icon="projects" subtitle="真实项目与本地工作区">
                <div className="rf-sci-source-list">
                  {projects.data?.length ? (
                    projects.data.map((project: ProjectInfo) => (
                      <button
                        key={project.id}
                        type="button"
                        className={`rf-sci-source ${project.id === projectId ? "is-active" : ""}`}
                        onClick={() => pickProject(project.id)}
                      >
                        <Icon name="projects" size={15} />
                        <span>{project.name}</span>
                      </button>
                    ))
                  ) : (
                    <p className="rf-hint">还没有项目。先打开一个本地文件夹，或直接发起研究。</p>
                  )}
                </div>
                <AttachProject
                  live={live}
                  onAttached={(project) => {
                    projects.reload();
                    setProjectId(project.id);
                    setCurrentProject(project);
                  }}
                />
              </DataCard>

              <DataCard title="最近对话" icon="chat" subtitle="来自本地运行记录">
                {recentChats.length ? (
                  <ul className="rf-sci-mini-list">
                    {recentChats.map((chat: Conversation) => (
                      <li key={chat.conversationId}>
                        <button type="button" onClick={() => navigate("/conversation")}>
                          <span>{chat.title || t("conv.newConversation")}</span>
                          <time>{formatClock(chat.updatedAt)}</time>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="chat" title={t("conv.noChats")} message={t("conv.noChatsMsg")} />
                )}
              </DataCard>
            </aside>

            <main className="rf-sci-main">
              <section className="rf-sci-hero">
                <div className="rf-sci-hero-head">
                  <p className="rf-sci-eyebrow">RESEARCH COPILOT</p>
                  <h2>{t("home.heroTitle")}</h2>
                  <p>{t("home.heroSub")}</p>
                </div>

                <div className="rf-home-composer">
                  <textarea
                    className="rf-home-input"
                    rows={4}
                    value={goal}
                    placeholder={t("home.placeholder")}
                    onChange={(event) => setGoal(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        start();
                      }
                    }}
                  />
                  <div className="rf-home-composer-foot">
                    <div className="rf-sci-context">
                      <Select
                        value={projectId}
                        onChange={(event) => pickProject(event.target.value)}
                        options={[{ value: "", label: t("home.noProject") }, ...projectOptions]}
                      />
                      <Select value={agentId} onChange={(event) => setAgentId(event.target.value)} options={agentOptions} />
                    </div>
                    <span className="rf-hint">{t("conv.enterSend")}</span>
                  </div>
                </div>

                <div className="rf-home-examples">
                  {EXAMPLE_GOAL_KEYS.map((key) => (
                    <button key={key} type="button" className="rf-home-example" onClick={() => setGoal(t(key))}>
                      {t(key)}
                    </button>
                  ))}
                </div>
              </section>

              <section className="rf-sci-capabilities">
                {QUICK_ENTRIES.map((entry) => (
                  <button key={entry.key} type="button" className="rf-sci-capability" onClick={() => navigate(entry.path)}>
                    <span className="rf-quick-icon"><Icon name={entry.icon} size={18} /></span>
                    <div>
                      <strong>{t(entry.key)}</strong>
                      <span>打开真实工作台</span>
                    </div>
                    <Icon name="chevronRight" size={15} />
                  </button>
                ))}
              </section>
            </main>

            <aside className="rf-sci-copilot">
              <DataCard title="智能体" icon="agent" subtitle="执行前可确认模型与权限">
                <label className="rf-sci-field">
                  <span>{t("home.agent")}</span>
                  <Select value={agentId} onChange={(event) => setAgentId(event.target.value)} options={agentOptions} />
                </label>
                <label className="rf-sci-field">
                  <span>{t("home.model")}</span>
                  <button type="button" className="rf-home-model" onClick={() => navigate("/models")}>
                    <strong>{provider.data?.model || t("home.modelUnknown")}</strong>
                    <span>{t("home.changeModel")}</span>
                  </button>
                </label>
                <div className="rf-sci-status">
                  <span className="rf-sci-dot" />
                  <span>{provider.data?.keyPresent ? "模型已配置" : "请先在模型中心确认密钥"}</span>
                </div>
              </DataCard>

              <DataCard title="最近任务" icon="list" subtitle="真实运行事件">
                {recentTasks.length ? (
                  <ul className="rf-sci-task-list">
                    {recentTasks.map((task: LiveTaskInfo) => (
                      <li key={task.id}>
                        <span>{task.title || task.id}</span>
                        <StatusBadge tone={TASK_TONE[task.state] ?? "mute"} label={task.state} dot />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon="list" title={t("conv.noTasks")} message={t("conv.noTasksMsg")} />
                )}
              </DataCard>
            </aside>
          </div>
        </div>
      </PageBody>
    </>
  );
}
