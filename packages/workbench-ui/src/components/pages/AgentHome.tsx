import { useEffect, useMemo, useState } from "react";

import type { AgentDefinition, Conversation, LiveTaskInfo, ProjectInfo } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { writeAgentDraft, type AgentDraft } from "../../lib/agentDraft";
import { Icon, type IconName } from "../../lib/icons";
import { formatClock } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { PageBody } from "./Page";
import { StatusBadge, type BadgeTone } from "../ui/Data";
import { Button } from "../ui/Button";
import { Select } from "../ui/Form";
import { AttachProject } from "../ui/AttachProject";

const QUICK_ENTRIES: { key: string; icon: IconName; path: string; hintKey: string }[] = [
  { key: "home.quick.literature", icon: "literature", path: "/literature", hintKey: "home.quick.literature.hint" },
  { key: "home.quick.thesis", icon: "thesis", path: "/thesis", hintKey: "home.quick.thesis.hint" },
  { key: "home.quick.evidence", icon: "evidence", path: "/evidence", hintKey: "home.quick.evidence.hint" },
  { key: "home.quick.gate", icon: "shield", path: "/quality", hintKey: "home.quick.gate.hint" },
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

  const projects = useAsync(async () => (live ? await live.listProjects() : []), [Boolean(live)]);
  const agents = useAsync(async () => (live ? await live.listAgents() : []), [Boolean(live)]);
  const tasks = useAsync(async () => (live ? await live.listTasks() : []), [Boolean(live)]);
  const conversations = useAsync(async () => (live ? await live.listConversations() : []), [Boolean(live)]);
  const provider = useAsync(async () => (live ? await live.getProviderStatus() : null), [Boolean(live)]);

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

  const recentTasks = (tasks.data ?? []).slice(0, 4);
  const recentChats = (conversations.data ?? [])
    .slice()
    .sort((a: Conversation, b: Conversation) => (a.updatedAt < b.updatedAt ? 1 : -1))
    .slice(0, 4);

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
    <PageBody padded={false}>
      <div className="rf-home2">
        <section className="rf-home2-hero">
          <h1>{t("home.heroTitle")}</h1>
          <p className="rf-home2-lead">{t("home.heroSub")}</p>

          <div className="rf-home2-composer">
            <textarea
              className="rf-home2-input"
              rows={3}
              aria-label={t("home.goalLabel")}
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
            <div className="rf-home2-foot">
              <div className="rf-home2-context">
                <Select
                  aria-label={t("home.project")}
                  value={projectId}
                  onChange={(event) => pickProject(event.target.value)}
                  options={[{ value: "", label: t("home.noProject") }, ...projectOptions]}
                />
                <Select
                  aria-label={t("home.agent")}
                  value={agentId}
                  onChange={(event) => setAgentId(event.target.value)}
                  options={agentOptions}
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
              <Button variant="primary" icon="spark" onClick={start} disabled={!goal.trim()}>
                {t("home.start")}
              </Button>
            </div>
          </div>

          <div className="rf-home2-examples">
            {EXAMPLE_GOAL_KEYS.map((key) => (
              <button key={key} type="button" onClick={() => setGoal(t(key))}>
                {t(key)}
              </button>
            ))}
          </div>

          <p className="rf-home2-model">
            {provider.data
              ? `${provider.data.model || provider.data.provider} · ${provider.data.keyPresent ? t("home.key.configured") : t("home.key.missing")}`
              : t("home.modelUnknown")}
            <button type="button" onClick={() => navigate("/models")}>
              {t("home.changeModel")}
            </button>
          </p>
        </section>

        <section className="rf-home2-links" aria-label={t("home.quick.literature")}>
          {QUICK_ENTRIES.map((entry) => (
            <button key={entry.key} type="button" onClick={() => navigate(entry.path)}>
              <Icon name={entry.icon} size={17} />
              <span>
                <strong>{t(entry.key)}</strong>
                <small>{t(entry.hintKey)}</small>
              </span>
              <Icon name="chevronRight" size={14} />
            </button>
          ))}
        </section>

        {recentChats.length || recentTasks.length ? (
          <section className="rf-home2-recent">
            {recentChats.length ? (
              <div>
                <h3>{t("home.recentChats")}</h3>
                <ul>
                  {recentChats.map((chat: Conversation) => (
                    <li key={chat.conversationId}>
                      <button type="button" onClick={() => navigate("/conversation")}>
                        <span>{chat.title || t("conv.newConversation")}</span>
                        <time>{formatClock(chat.updatedAt)}</time>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {recentTasks.length ? (
              <div>
                <h3>{t("home.recentTasks")}</h3>
                <ul>
                  {recentTasks.map((task: LiveTaskInfo) => (
                    <li key={task.id}>
                      <button type="button" onClick={() => navigate("/conversation")}>
                        <span>{task.title || task.id}</span>
                        <StatusBadge tone={TASK_TONE[task.state] ?? "mute"} label={task.state} dot />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </section>
        ) : null}
      </div>
    </PageBody>
  );
}
