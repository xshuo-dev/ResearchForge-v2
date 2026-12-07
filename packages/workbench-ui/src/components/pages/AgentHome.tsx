import { useEffect, useMemo, useState } from "react";

import type { AgentDefinition, Conversation, LiveTaskInfo, ProjectInfo } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { writeAgentDraft, type AgentDraft } from "../../lib/agentDraft";
import { Icon, type IconName } from "../../lib/icons";
import { formatClock } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader } from "./Page";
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
      <PageHeader icon="spark" title={t("home.title")} subtitle={t("home.subtitle")} />
      <PageBody>
        <section className="rf-home-hero">
          <div className="rf-home-hero-head">
            <h2>{t("home.heroTitle")}</h2>
            <p>{t("home.heroSub")}</p>
          </div>

          <div className="rf-home-composer">
            <textarea
              className="rf-home-input"
              rows={3}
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
              <span className="rf-hint">{t("conv.enterSend")}</span>
              <Button variant="primary" icon="spark" onClick={start} disabled={!goal.trim()}>
                {t("home.start")}
              </Button>
            </div>
          </div>

          <div className="rf-home-controls">
            <div className="rf-home-control">
              <span>{t("home.project")}</span>
              <Select
                value={projectId}
                onChange={(event) => pickProject(event.target.value)}
                options={[{ value: "", label: t("home.noProject") }, ...projectOptions]}
              />
              <AttachProject
                live={live}
                onAttached={(project) => {
                  projects.reload();
                  setProjectId(project.id);
                  setCurrentProject(project);
                }}
              />
            </div>
            <label className="rf-home-control">
              <span>{t("home.agent")}</span>
              <Select value={agentId} onChange={(event) => setAgentId(event.target.value)} options={agentOptions} />
              <span className="rf-home-hint">{t("home.agentHint")}</span>
            </label>
            <div className="rf-home-control">
              <span>{t("home.model")}</span>
              <button type="button" className="rf-home-model" onClick={() => navigate("/models")}>
                <strong>{provider.data?.model || t("home.modelUnknown")}</strong>
                <span>{t("home.changeModel")}</span>
              </button>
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

        <div className="rf-home-quick">
          {QUICK_ENTRIES.map((entry) => (
            <button key={entry.key} type="button" className="rf-quick-card" onClick={() => navigate(entry.path)}>
              <span className="rf-quick-icon">
                <Icon name={entry.icon} size={18} />
              </span>
              <span>{t(entry.key)}</span>
            </button>
          ))}
        </div>

        <div className="rf-home-lists">
          <DataCard
            title={t("home.recentTasks")}
            icon="list"
            subtitle={t("home.recentTasksSub")}
            actions={
              <Button size="sm" variant="ghost" icon="refresh" onClick={() => tasks.reload()}>
                {t("mk.refresh")}
              </Button>
            }
          >
            {tasks.loading ? (
              <p className="rf-hint">{t("data.loading")}</p>
            ) : recentTasks.length ? (
              <ul className="rf-home-list">
                {recentTasks.map((task: LiveTaskInfo) => (
                  <li key={task.id}>
                    <button type="button" className="rf-home-row" onClick={() => navigate("/conversation")}>
                      <span className="rf-home-row-main">{task.title || task.id}</span>
                      <StatusBadge tone={TASK_TONE[task.state] ?? "mute"} label={task.state} dot />
                      <span className="rf-home-row-meta">{formatClock(task.updatedAt)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState icon="list" title={t("conv.noTasks")} message={t("conv.noTasksMsg")} />
            )}
          </DataCard>

          <DataCard
            title={t("home.recentChats")}
            icon="chat"
            subtitle={t("home.recentChatsSub")}
            actions={
              <Button size="sm" variant="ghost" icon="refresh" onClick={() => conversations.reload()}>
                {t("mk.refresh")}
              </Button>
            }
          >
            {conversations.loading ? (
              <p className="rf-hint">{t("data.loading")}</p>
            ) : recentChats.length ? (
              <ul className="rf-home-list">
                {recentChats.map((chat: Conversation) => (
                  <li key={chat.conversationId}>
                    <button type="button" className="rf-home-row" onClick={() => navigate("/conversation")}>
                      <span className="rf-home-row-main">{chat.title || t("conv.newConversation")}</span>
                      <span className="rf-home-row-meta">{formatClock(chat.updatedAt)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState icon="chat" title={t("conv.noChats")} message={t("conv.noChatsMsg")} />
            )}
          </DataCard>
        </div>
      </PageBody>
    </>
  );
}
