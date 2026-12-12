import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type {
  ConversationMessage,
  ConfirmPlanResult,
  ProjectFile,
  RfEvent,
  TaskPlan,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { Icon } from "../../lib/icons";
import { formatBytes, formatClock, stateTone, useStateLabel } from "../../lib/format";
import { PageBody } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge, type BadgeTone } from "../ui/Data";
import { AttachProject } from "../ui/AttachProject";
import { Button, IconButton } from "../ui/Button";
import { Select } from "../ui/Form";
import { Tabs } from "../ui/Nav";
import { useT } from "../../lib/i18n";
import { takeAgentDraft } from "../../lib/agentDraft";
import {
  ToolCallItem,
  type ExecutionLogEntry,
  type ExecutionStatus,
} from "../ui/Harness";
import Timeline from "../Timeline";

const EXAMPLE_GOAL_KEYS = ["conv.exampleGoal1", "conv.exampleGoal2", "conv.exampleGoal3"];

type RuntimeState = "checking" | "live" | "disconnected";

const TOOL_EVENTS = new Set(["tool.started", "tool.finished", "tool.error"]);

/** Map a raw runtime event type onto the harness execution status. */
function eventStatus(type: string): ExecutionStatus {
  if (type === "tool.error" || type === "task.failed") return "failed";
  if (type === "task.cancelled" || type === "task.interrupted" || type === "task.paused") return "cancelled";
  if (
    type === "tool.started" ||
    type === "task.created" ||
    type === "task.started" ||
    type === "agent.dispatched" ||
    type === "approval.requested"
  ) {
    return "running";
  }
  if (
    type === "tool.finished" ||
    type === "artifact.created" ||
    type === "approval.granted" ||
    type === "approval.denied" ||
    type === "task.completed"
  ) {
    return "completed";
  }
  return "pending";
}

/** Read a payload field as display text without inventing a value. */
function payloadText(payload: Record<string, unknown> | undefined, key: string): string {
  const value = payload?.[key];
  if (value == null || value === "") return "";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

type Phase =
  | "empty"
  | "ready"
  | "sending"
  | "streaming"
  | "planning"
  | "executing"
  | "waiting-approval"
  | "completed"
  | "failed"
  | "runtime-disconnected";

const PHASE_TONE: Record<Phase, BadgeTone> = {
  empty: "mute",
  ready: "info",
  sending: "accent",
  streaming: "accent",
  planning: "accent",
  executing: "info",
  "waiting-approval": "warn",
  completed: "ok",
  failed: "bad",
  "runtime-disconnected": "warn",
};

const PHASE_KEY: Record<Phase, string> = {
  empty: "conv.phaseEmpty",
  ready: "conv.phaseReady",
  sending: "conv.phaseSending",
  streaming: "conv.phaseStreaming",
  planning: "conv.phasePlanning",
  executing: "conv.phaseExecuting",
  "waiting-approval": "conv.phaseWaitingApproval",
  completed: "conv.phaseCompleted",
  failed: "conv.phaseFailed",
  "runtime-disconnected": "conv.phaseDisconnected",
};

export default function ConversationWorkspace() {
  const { live, navigate, notify, setCurrentProject } = useWorkbench();
  const t = useT();
  const stateLabel = useStateLabel();

  // Model options come from the provider pool (models ticked in Model Center).
  // "auto" keeps whatever the model centre has configured.
  const [poolModels, setPoolModels] = useState<Array<{ value: string; label: string; providerId: string }>>([]);
  const MODEL_OPTIONS = [
    { value: "auto", label: t("conv.modelAuto") },
    ...poolModels.map((m) => ({ value: m.value, label: m.label })),
  ];

  // Load selected models from the registry (or local preview storage).
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const raw = localStorage.getItem("rf.provider-pool.preview");
        const host = live as unknown as { providerRequest?: (m: string, p: string, b?: unknown) => Promise<unknown> } | null;
        type PoolRegistry = { providers: Array<{ id: string; name: string; selectedModels?: string[]; models?: string[] }> };
        let registry: PoolRegistry | null = null;
        if (host?.providerRequest) {
          try { registry = (await host.providerRequest("GET", "/v1/providers")) as PoolRegistry; }
          catch { /* static preview */ }
        }
        if (!registry && raw) registry = JSON.parse(raw) as PoolRegistry;
        if (cancelled || !registry?.providers) return;
        const models = registry.providers.flatMap((provider) =>
          (provider.selectedModels ?? provider.models ?? []).map((model) => ({
            value: `${provider.id}::${model}`,
            label: `${model} · ${provider.name}`,
            providerId: provider.id,
          })),
        );
        setPoolModels(models);
      } catch { /* leave options empty; auto still works */ }
    };
    void load();
    return () => { cancelled = true; };
  }, [live]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [plan, setPlan] = useState<TaskPlan | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [created, setCreated] = useState<ConfirmPlanResult | null>(null);
  const [phaseError, setPhaseError] = useState<string | null>(null);
  const [modelChoice, setModelChoice] = useState("auto");

  /**
   * Apply a provider switch for real: POST /v1/provider through the live client.
   * "auto" means "keep whatever the model centre has configured"; it is not a
   * provider, so it only resets the local selection.
   */
  const applyModelChoice = async (value: string) => {
    setModelChoice(value);
    if (value === "auto") return;
    const entry = poolModels.find((m) => m.value === value);
    if (!entry) return;
    try {
      const host = live as unknown as { providerRequest?: (m: string, p: string, b?: unknown) => Promise<unknown> } | null;
      if (host?.providerRequest) {
        // Activate the provider and remember the chosen model in legacy config
        // so every downstream service resolves the same model.
        await host.providerRequest("POST", `/v1/providers/${entry.providerId}/activate`, {});
        const [providerId, model] = value.split("::");
        await host.providerRequest("POST", `/v1/providers/${providerId}/models/activate`, { model });
        // Update the local preview registry as well so both views agree.
        const raw = localStorage.getItem("rf.provider-pool.preview");
        if (raw) {
          const reg = JSON.parse(raw) as { activeProviderId: string };
          reg.activeProviderId = providerId;
          localStorage.setItem("rf.provider-pool.preview", JSON.stringify(reg));
        }
      }
      notify({ tone: "ok", title: t("conv.modelApplied"), message: entry.label });
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : String(cause);
      notify({ tone: "bad", title: t("conv.modelApplyFailed"), message });
    }
  };

  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [agentPrompt, setAgentPrompt] = useState("");
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [runningAgent, setRunningAgent] = useState(false);

  const [runtimeState, setRuntimeState] = useState<RuntimeState>("checking");
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [activityTab, setActivityTab] = useState<"tools" | "trace" | "files" | "approvals">("tools");
  const [events, setEvents] = useState<RfEvent[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);

  const eventUnsubRef = useRef<(() => void) | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const conversations = useAsync(async () => (live ? await live.listConversations() : []), [live]);
  const agents = useAsync(async () => (live ? await live.listAgents() : []), [live]);
  const projects = useAsync(async () => (live ? await live.listProjects() : []), [live]);
  const tasks = useAsync(async () => (live ? await live.listTasks(activeProjectId ?? undefined) : []), [live, activeProjectId]);
  const files = useAsync(async () => (live && activeProjectId ? await live.listProjectFiles(activeProjectId) : []), [live, activeProjectId]);
  const approvals = useAsync(async () => (live ? await live.listApprovals("pending") : []), [live]);

  const checkRuntime = useCallback(async () => {
    if (!live || !live.runtimeInfo) {
      setRuntimeState("disconnected");
      return;
    }
    setRuntimeState("checking");
    try {
      const info = await live.runtimeInfo();
      setRuntimeState(info.status === "live" ? "live" : "disconnected");
    } catch {
      setRuntimeState("disconnected");
    }
  }, [live]);

  // A goal typed on the Agent-first home arrives here once: prefill the composer
  // and the picked project/agent, then drop the draft.
  useEffect(() => {
    const draft = takeAgentDraft();
    if (!draft) return;
    setInput(draft.goal);
    if (draft.agentId) setSelectedAgentId(draft.agentId);
    if (draft.projectId) setActiveProjectId(draft.projectId);
    // Mount-only by design: the draft is consumed exactly once.
  }, []);

  useEffect(() => {
    void checkRuntime();
  }, [checkRuntime]);
  const openConversation = useCallback(async (id: string) => {
    setSelectedId(id);
    setPlan(null);
    setCreated(null);
    setPhaseError(null);
    setEvents([]);
    if (!live) return;
    try {
      const result = await live.getConversation(id);
      setMessages(result.messages);
      if (result.conversation.projectId) setActiveProjectId(result.conversation.projectId);
    } catch (error) {
      setPhaseError(live.errorMessage(error));
      setMessages([]);
    }
  }, [live]);

  const newConversation = useCallback(() => {
    setSelectedId(null);
    setMessages([]);
    setPlan(null);
    setCreated(null);
    setPhaseError(null);
    setEvents([]);
    setActiveProjectId(null);
    setInput("");
  }, []);

  const send = useCallback(async () => {
    const content = input.trim();
    if (!content || sending) return;
    if (!live) {
      setPhaseError(t("conv.runtimeNotConnected"));
      return;
    }
    setSending(true);
    setPhaseError(null);
    setPlan(null);
    setCreated(null);

    let convId = selectedId;
    try {
      if (!convId) {
        const conv = await live.createConversation(content.slice(0, 28) || t("conv.newConversation"));
        convId = conv.conversationId;
        setSelectedId(convId);
      }
      const optimistic: ConversationMessage = {
        messageId: "local-" + Date.now(),
        conversationId: convId,
        role: "user",
        content,
        meta: {},
        createdAt: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimistic]);
      setInput("");

      const result = await live.sendConversationMessage(convId, content);
      setMessages((prev) => [
        ...prev.filter((m) => m.messageId !== optimistic.messageId),
        result.userMessage,
        result.assistantMessage,
      ]);
      if (result.plan && result.plan.tasks.length > 0) setPlan(result.plan);
      if (result.conversation.projectId) setActiveProjectId(result.conversation.projectId);
      conversations.reload();
    } catch (error) {
      setPhaseError(live.errorMessage(error));
      setMessages((prev) => prev.filter((m) => !m.messageId.startsWith("local-")));
    } finally {
      setSending(false);
    }
  }, [input, sending, selectedId, live, conversations]);

  const confirm = useCallback(async () => {
    if (!selectedId || !live || !plan) return;
    setConfirming(true);
    setPhaseError(null);
    try {
      const result = await live.confirmConversationPlan(selectedId, plan);
      setCreated(result);
      setPlan(null);
      setMessages((prev) => [...prev, result.message]);
      if (result.project.id) setActiveProjectId(result.project.id);
      tasks.reload();
      files.reload();
      approvals.reload();
      conversations.reload();
      notify({ tone: "ok", title: t("conv.projectCreated"), message: result.project.name });
    } catch (error) {
      setPhaseError(live.errorMessage(error));
    } finally {
      setConfirming(false);
    }
  }, [selectedId, live, plan, tasks, files, approvals, conversations, notify]);

  const startEventStream = useCallback(
    async (taskId: string) => {
      if (!live) return;
      try {
        const unsub = await live.subscribeEvents(taskId, (event) => {
          setEvents((prev) => [...prev, event]);
          // Task state changes are exactly what the three lists show; refreshing on
          // each event keeps them current without a fixed-interval poll.
          if (
            event.type === "task.started" ||
            event.type === "task.completed" ||
            event.type === "task.failed" ||
            event.type === "agent.completed" ||
            event.type === "agent.failed" ||
            event.type === "tool.invoked" ||
            event.type === "approval.requested"
          ) {
            tasks.reload();
            approvals.reload();
            files.reload();
          }
        });
        eventUnsubRef.current = unsub;
      } catch {
        setEvents((prev) => [
          ...prev,
          {
            schema: "rf.task.event.v1",
            task_id: taskId,
            seq: prev.length + 1,
            ts: new Date().toISOString(),
            type: "stream.error",
            source: "ui",
            payload: { message: t("conv.streamError") },
          } as unknown as RfEvent,
        ]);
      }
    },
    [live],
  );

  const runAgent = useCallback(
    async (agentId: string, prompt: string, projectId: string) => {
      if (runningAgent) return;
      if (!live) {
        setPhaseError(t("conv.agentRuntimeNotConnected"));
        return;
      }
      if (!projectId) {
        setPhaseError(t("conv.noProjectForAgent"));
        return;
      }
      setRunningAgent(true);
      setPhaseError(null);
      setEvents([]);
      try {
        const result = await live.runAgent(agentId, {
          projectId,
          prompt,
          title: agentId + " task",
          approvalMode: "always",
          maxIterations: 8,
          timeoutSeconds: 900,
        });
        setActiveTaskId(result.taskId);
        await startEventStream(result.taskId);
        tasks.reload();
        approvals.reload();
        files.reload();
        // The SSE stream already reports task progress live, so the three lists only
        // need a refresh when an event actually arrives. A slow idle timer keeps them
        // honest if the stream drops silently, instead of hitting three endpoints every
        // 2.5 s while nothing is happening.
        if (pollRef.current) clearInterval(pollRef.current);
        pollRef.current = setInterval(
          () => {
            tasks.reload();
            approvals.reload();
            files.reload();
          },
          15000,
        );
      } catch (error) {
        setPhaseError(live.errorMessage(error));
        setRunningAgent(false);
        if (pollRef.current) {
          clearInterval(pollRef.current);
          pollRef.current = null;
        }
      }
    },
    [live, startEventStream, tasks, approvals, files],
  );


  const decideApproval = useCallback(
    async (approvalId: string, decision: "approve" | "deny") => {
      if (!live) return;
      try {
        await live.decideApproval(approvalId, decision);
        approvals.reload();
        files.reload();
      } catch (error) {
        setPhaseError(live.errorMessage(error));
      }
    },
    [live, approvals, files],
  );

  const stop = useCallback(() => {
    setSending(false);
    setRunningAgent(false);
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    if (eventUnsubRef.current) {
      eventUnsubRef.current();
      eventUnsubRef.current = null;
    }
    setActiveTaskId(null);
    notify({ tone: "warn", title: t("conv.taskStopped") });
  }, [notify]);

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (eventUnsubRef.current) eventUnsubRef.current();
    };
  }, []);
  const phase = useMemo<Phase>(() => {
    if (phaseError) return "failed";
    if ((approvals.data ?? []).some((a) => a.decision === "pending")) return "waiting-approval";
    if (runningAgent) return "executing";
    if (confirming) return "planning";
    if (sending) return "streaming";
    if (created) return "completed";
    if (runtimeState === "disconnected") return "runtime-disconnected";
    if (messages.length === 0 && !selectedId) return "empty";
    return "ready";
  }, [phaseError, approvals.data, runningAgent, confirming, sending, created, runtimeState, messages.length, selectedId]);

  const agentOptions = useMemo(
    () => (agents.data ?? []).map((a) => ({ value: a.id, label: a.name })),
    [agents.data],
  );

  const activeProject = useMemo(
    () => (projects.data ?? []).find((p) => p.id === activeProjectId) ?? null,
    [projects.data, activeProjectId],
  );

  // Publish the real active project to the workspace header.
  useEffect(() => {
    setCurrentProject(activeProject);
  }, [activeProject, setCurrentProject]);

  const toolCalls = useMemo(
    () =>
      [...events]
        .filter((ev) => TOOL_EVENTS.has(ev.type))
        .map((ev, index) => ({
          id: `${ev.task_id}-${ev.seq}-${index}`,
          name: payloadText(ev.payload, "tool_name") || ev.type,
          status: eventStatus(ev.type),
          ts: formatClock(ev.ts),
          args: ev.type === "tool.started" ? payloadText(ev.payload, "action") : "",
          result:
            ev.type === "tool.finished"
              ? payloadText(ev.payload, "observation")
              : ev.type === "tool.error"
                ? payloadText(ev.payload, "error")
                : "",
        }))
        .reverse(),
    [events],
  );

  const logEntries = useMemo<ExecutionLogEntry[]>(
    () =>
      [...events]
        .filter((ev) => !TOOL_EVENTS.has(ev.type))
        .map((ev, index) => ({
          id: `${ev.task_id}-${ev.seq}-${index}`,
          ts: formatClock(ev.ts),
          type: ev.type,
          status: eventStatus(ev.type),
          message:
            payloadText(ev.payload, "text") ||
            payloadText(ev.payload, "summary") ||
            payloadText(ev.payload, "error") ||
            payloadText(ev.payload, "reason"),
        }))
        .reverse(),
    [events],
  );

  return (
    <PageBody padded={false} className="rf-conv-page">
      <div className={["rf-conv-layout", rightCollapsed ? "is-right-collapsed" : ""].filter(Boolean).join(" ")}>
        {/* ---------------------------------------------------------- left rail */}
        <aside className="rf-conv-rail">
          <Button variant="primary" block icon="plus" onClick={() => void newConversation()}>
            {t("conv.newChat")}
          </Button>

          <DataCard title={t("conv.historyChats")} icon="chat" padded={false}>
            {conversations.loading ? (
              <LoadingState label={t("conv.loadingChats")} />
            ) : conversations.error ? (
              <ErrorState message={conversations.error} onRetry={() => void conversations.reload()} />
            ) : (conversations.data ?? []).length === 0 ? (
              <EmptyState icon="chat" title={t("conv.noChats")} message={t("conv.noChatsMsg")} />
            ) : (
              <ul className="rf-conv-list">
                {(conversations.data ?? []).map((conv) => (
                  <li key={conv.conversationId}>
                    <button
                      type="button"
                      className={["rf-conv-item", selectedId === conv.conversationId ? "is-active" : ""].filter(Boolean).join(" ")}
                      onClick={() => void openConversation(conv.conversationId)}
                    >
                      <span className="rf-conv-item-title">{conv.title}</span>
                      <span className="rf-conv-msg-time">{formatClock(conv.updatedAt)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </DataCard>

          <DataCard title={t("conv.quickEntries")} icon="grid" padded={false}>
            <div className="rf-conv-quick">
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/projects")}>
                <Icon name="projects" size={15} />{t("conv.quickProjects")}
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/agent")}>
                <Icon name="agent" size={15} />{t("conv.quickAgents")}
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/models")}>
                <Icon name="model" size={15} />{t("conv.quickModels")}
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/skills")}>
                <Icon name="skills" size={15} />{t("conv.quickSkills")}
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/settings")}>
                <Icon name="settings" size={15} />{t("conv.quickSettings")}
              </button>
            </div>
          </DataCard>
        </aside>
        {/* ---------------------------------------------------------- center */}
        <section className="rf-conv-center">
          <div className="rf-conv-stage">
            <StatusBadge tone={PHASE_TONE[phase]} label={t(PHASE_KEY[phase])} dot />
            {activeTaskId ? (
              <span className="rf-conv-stage-task">
                <Icon name="activity" size={14} />
                {t("conv.taskPrefix")} {activeTaskId.slice(0, 8)}
              </span>
            ) : null}
            <IconButton
              icon={rightCollapsed ? "chevronRight" : "chevronLeft"}
              size="sm"
              variant="plain"
              title={rightCollapsed ? t("conv.expandRight") : t("conv.collapseRight")}
              onClick={() => setRightCollapsed((v) => !v)}
            />
          </div>

          {runtimeState === "checking" ? (
            <div className="rf-conv-notice rf-conv-notice--mute">
              <Icon name="info" size={16} />
              <span className="rf-conv-notice-body">{t("conv.checkingRuntime")}</span>
            </div>
          ) : null}

          {runtimeState === "disconnected" ? (
            <div className="rf-conv-notice rf-conv-notice--warn">
              <Icon name="alert" size={16} />
              <div className="rf-conv-notice-body">
                <strong>{t("conv.executorDisconnected")}</strong>
                <span>{t("conv.executorDisconnectedMsg")}</span>
                <Button variant="subtle" size="sm" icon="refresh" onClick={() => void checkRuntime()}>
                  {t("conv.recheck")}
                </Button>
              </div>
            </div>
          ) : null}

          {phaseError ? (
            <div className="rf-conv-notice rf-conv-notice--bad">
              <Icon name="alert" size={16} />
              <div className="rf-conv-notice-body">
                <strong className="rf-conv-notice-error">{t("conv.executionFailed")}</strong>
                <span className="rf-conv-notice-error">{phaseError}</span>
              </div>
            </div>
          ) : null}

          <div className="rf-conv-messages">
            {messages.length === 0 ? (
              <EmptyState
                icon="spark"
                title={t("conv.startResearch")}
                message={t("conv.startResearchMsg")}
                action={
                  <div className="rf-conv-examples">
                    {EXAMPLE_GOAL_KEYS.map((key) => (
                      <button key={key} type="button" className="rf-conv-example" onClick={() => setInput(t(key))}>
                        {t(key)}
                      </button>
                    ))}
                  </div>
                }
              />
            ) : (
              <ul className="rf-conv-thread">
                {messages.map((msg) => (
                  <li key={msg.messageId} className={["rf-conv-msg", msg.role === "user" ? "rf-conv-msg--user" : ""].filter(Boolean).join(" ")}>
                    <div className="rf-conv-msg-head">
                      <span className="rf-conv-msg-role">{msg.role === "user" ? t("conv.roleMe") : t("conv.roleAgent")}</span>
                      <span className="rf-conv-msg-time">{formatClock(msg.createdAt)}</span>
                    </div>
                    <div className="rf-conv-msg-body">{msg.content}</div>
                  </li>
                ))}
                {sending ? (
                  <li className="rf-conv-msg rf-conv-msg--pending">
                    <div className="rf-conv-msg-head">
                      <span className="rf-conv-msg-role">{t("conv.roleAgent")}</span>
                    </div>
                    <div className="rf-conv-msg-body">
                      <span className="rf-conv-stream-dots">
                        <span /><span /><span />
                      </span>
                    </div>
                  </li>
                ) : null}
              </ul>
            )}
          </div>

          {plan ? (
            <DataCard
              title={t("conv.planTitle")}
              subtitle={t("conv.planSub")}
              icon="research"
              tone="accent"
              actions={<StatusBadge tone="warn" label={t("conv.pendingConfirm")} dot />}
            >
              <dl className="rf-conv-plan-fields">
                <div><dt>{t("conv.planProjectName")}</dt><dd>{plan.projectTitle}</dd></div>
                <div><dt>{t("conv.planDirection")}</dt><dd>{plan.researchDirection}</dd></div>
                <div><dt>{t("conv.planDiscipline")}</dt><dd>{plan.discipline}</dd></div>
                <div><dt>{t("conv.planDegree")}</dt><dd>{plan.degree}</dd></div>
                {plan.goals.length ? <div><dt>{t("conv.planGoals")}</dt><dd>{plan.goals.join("；")}</dd></div> : null}
                {plan.researchQuestions.length ? <div><dt>{t("conv.planQuestions")}</dt><dd>{plan.researchQuestions.join("；")}</dd></div> : null}
                {plan.scope ? <div><dt>{t("conv.planScope")}</dt><dd>{plan.scope}</dd></div> : null}
                {plan.method ? <div><dt>{t("conv.planMethod")}</dt><dd>{plan.method}</dd></div> : null}
              </dl>
              <ul className="rf-conv-tasks">
                {plan.tasks.map((task, index) => (
                  <li key={task.id}>
                    <span className="rf-conv-task-index">{index + 1}</span>
                    <span className="rf-conv-task-title">{task.title}</span>
                    <StatusBadge tone="info" label={task.agent} />
                  </li>
                ))}
              </ul>
              <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                <Button variant="primary" icon="check" loading={confirming} onClick={() => void confirm()}>
                  {t("conv.confirmCreate")}
                </Button>
                <Button variant="ghost" onClick={() => setPlan(null)}>{t("conv.cancel")}</Button>
              </div>
            </DataCard>
          ) : null}

          {created ? (
            <DataCard title={t("conv.projectCreated")} icon="check" tone="ok" actions={<StatusBadge tone="ok" label={t("conv.done")} dot />}>
              <p className="rf-conv-created-title">{created.project.name}</p>
              <p className="rf-conv-muted">{t("conv.workspace")}{created.project.root}</p>
              <ul className="rf-conv-tasks">
                {created.tasks.map((task, index) => (
                  <li key={task.taskId}>
                    <span className="rf-conv-task-index">{index + 1}</span>
                    <span className="rf-conv-task-title">{task.title}</span>
                    <StatusBadge tone="info" label={task.agent} />
                  </li>
                ))}
              </ul>
              <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                <Button variant="secondary" icon="projects" onClick={() => navigate("/projects")}>{t("conv.openProject")}</Button>
                <Button variant="secondary" icon="thesis" onClick={() => navigate("/thesis")}>{t("conv.thesisWorkspace")}</Button>
              </div>
            </DataCard>
          ) : null}

          {/* Composer — always visible, regardless of runtime state */}
          <div className="rf-conv-composer">
            <div className="rf-conv-composer-top">
              <Select
                options={MODEL_OPTIONS}
                value={modelChoice}
                onChange={(event) => void applyModelChoice(event.target.value)}
                className="rf-conv-agent-select"
                aria-label={t("home.model")}
              />
              <span className="rf-conv-hint">{t("conv.enterSend")}</span>
            </div>
            <div className="rf-conv-composer-row">
              <textarea
                className="rf-conv-textarea"
                aria-label={t("conv.messageLabel")}
                value={input}
                placeholder={
                  live
                    ? t("conv.placeholderLive")
                    : t("conv.placeholderOffline")
                }
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void send();
                  }
                }}
              />
              {sending ? (
                <IconButton icon="stop" size="md" variant="primary" title={t("conv.stopGenerating")} onClick={() => void stop()} />
              ) : (
                <Button variant="primary" icon="play" disabled={!input.trim()} onClick={() => void send()}>
                  {t("conv.send")}
                </Button>
              )}
            </div>
          </div>
        </section>
        {/* --------------------------------------------------------- right panel */}
        {!rightCollapsed ? (
          <aside className="rf-conv-right">
            <DataCard title={t("conv.currentProject")} icon="projects" padded={false}>
              <div className="rf-conv-attach">
                <AttachProject
                  live={live}
                  onAttached={(project) => {
                    projects.reload();
                    setActiveProjectId(project.id);
                    setCurrentProject(project);
                  }}
                />
              </div>
              {activeProject ? (
                <div className="rf-conv-kv">
                  <StatusBadge tone="info" label={activeProject.name} dot />
                  <span className="rf-conv-muted">{activeProject.root}</span>
                </div>
              ) : (
                <EmptyState icon="projects" title={t("conv.selectProject")} message={t("conv.selectProjectMsg")} />
              )}
            </DataCard>

            <DataCard title={t("conv.taskPlan")} icon="research" padded={false}>
              {plan ? (
                <ul className="rf-conv-tasks">
                  {plan.tasks.map((task, index) => (
                    <li key={task.id}>
                      <span className="rf-conv-task-index">{index + 1}</span>
                      <span className="rf-conv-task-title">{task.title}</span>
                    </li>
                  ))}
                </ul>
              ) : tasks.loading ? (
                <LoadingState label={t("conv.loadingTasks")} />
              ) : (tasks.data ?? []).length === 0 ? (
                <EmptyState icon="research" title={t("conv.noTasks")} message={t("conv.noTasksMsg")} />
              ) : (
                <ul className="rf-conv-tasks">
                  {(tasks.data ?? []).map((task) => (
                    <li key={task.id}>
                      <span className="rf-conv-task-index">·</span>
                      <span className="rf-conv-task-title">{task.title}</span>
                      <StatusBadge tone={stateTone(task.state) as BadgeTone} label={stateLabel(task.state)} />
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>

            <DataCard title={t("conv.dispatchAgent")} icon="agent" padded={false}>
              <div className="rf-conv-agent-select">
                <Select
                  options={agentOptions}
                  value={selectedAgentId}
                  onChange={(event) => setSelectedAgentId(event.target.value)}
                  aria-label={t("home.agent")}
                />
              </div>
              <textarea
                className="rf-conv-agent-prompt"
                aria-label={t("conv.agentPromptLabel")}
                value={agentPrompt}
                placeholder={t("conv.agentPromptPlaceholder")}
                onChange={(event) => setAgentPrompt(event.target.value)}
              />
              <Button
                variant="primary"
                block
                icon="play"
                loading={runningAgent}
                disabled={!selectedAgentId || !agentPrompt.trim() || !activeProjectId || runningAgent}
                onClick={() => void runAgent(selectedAgentId, agentPrompt, activeProjectId ?? "")}
              >
                {runningAgent ? t("conv.runningAgent") : t("conv.runAgent")}
              </Button>
              {!activeProjectId ? (
                <p className="rf-conv-muted">{t("conv.needProjectFirst")}</p>
              ) : null}
            </DataCard>

            <DataCard
              title={t("conv.activity")}
              icon="list"
              padded={false}
              subtitle={t("conv.activitySub")}
            >
              <Tabs
                variant="line"
                value={activityTab}
                onChange={(id) => setActivityTab(id as "tools" | "trace" | "files" | "approvals")}
                items={[
                  { id: "tools", label: t("conv.toolCalls"), count: toolCalls.length },
                  { id: "trace", label: t("conv.executionTrace"), count: logEntries.length },
                  { id: "files", label: t("conv.fileChanges"), count: (files.data ?? []).length },
                  { id: "approvals", label: t("conv.approvals"), count: (approvals.data ?? []).length },
                ]}
              />
              <div className="rf-conv-activity">
                {activityTab === "tools" ? (
                  toolCalls.length === 0 ? (
                    <p className="rf-conv-activity-empty">{t("conv.noToolCallsMsg")}</p>
                  ) : (
                    <div className="rf-conv-toolcalls">
                      {toolCalls.slice(0, 30).map((call) => (
                        <ToolCallItem key={call.id} name={`${call.name} · ${call.ts}`} status={call.status} args={call.args} result={call.result} />
                      ))}
                    </div>
                  )
                ) : null}

                {activityTab === "trace" ? (
                  logEntries.length === 0 ? (
                    <p className="rf-conv-activity-empty">{t("conv.noEventsMsg")}</p>
                  ) : (
                    <Timeline
                      events={logEntries.map((entry, index) => ({
                        schema: "rf.task.event.v1",
                        seq: index + 1,
                        type: entry.type,
                        ts: entry.ts,
                        task_id: activeTaskId ?? "",
                        payload: { text: entry.message, status: entry.status },
                        source: { runtime: "workbench-ui", raw_event_type: null, raw_event_id: null },
                      }))}
                    />
                  )
                ) : null}

                {activityTab === "files" ? (
                  files.loading ? (
                    <LoadingState label={t("conv.loadingFiles")} />
                  ) : (files.data ?? []).length === 0 ? (
                    <p className="rf-conv-activity-empty">
                      {activeProjectId ? t("conv.noFilesMsgProject") : t("conv.noFilesMsgNoProject")}
                    </p>
                  ) : (
                    <ul className="rf-conv-files">
                      {([...(files.data ?? [])] as ProjectFile[]).sort((a, b) => (b.modifiedMs ?? 0) - (a.modifiedMs ?? 0)).map((f) => (
                        <li key={f.path} className="rf-conv-file">
                          <Icon name="file" size={14} />
                          <span className="rf-conv-file-name">{f.path}</span>
                          <span className="rf-conv-event-time">{formatBytes(f.bytes)}</span>
                        </li>
                      ))}
                    </ul>
                  )
                ) : null}

                {activityTab === "approvals" ? (
                  approvals.loading ? (
                    <LoadingState label={t("conv.loadingApprovals")} />
                  ) : (approvals.data ?? []).length === 0 ? (
                    <p className="rf-conv-activity-empty">{t("conv.noApprovalsMsg")}</p>
                  ) : (
                    <ul className="rf-conv-approvals">
                      {(approvals.data ?? []).map((ap) => (
                        <li key={ap.approvalId} className="rf-conv-approval">
                          <div className="rf-conv-approval-head">
                            <StatusBadge tone="warn" label={ap.kind} dot />
                            <span className="rf-conv-event-time">{formatClock(ap.requestedAt)}</span>
                          </div>
                          <div className="rf-conv-approval-actions">
                            <Button variant="primary" size="sm" icon="check" onClick={() => void decideApproval(ap.approvalId, "approve")}>
                              {t("conv.approve")}
                            </Button>
                            <Button variant="danger" size="sm" icon="close" onClick={() => void decideApproval(ap.approvalId, "deny")}>
                              {t("conv.deny")}
                            </Button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )
                ) : null}
              </div>
            </DataCard>
          </aside>
        ) : null}
      </div>
    </PageBody>
  );
}
