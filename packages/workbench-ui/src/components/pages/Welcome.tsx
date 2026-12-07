import { useState } from "react";

import { useWorkbench } from "../WorkbenchContext";
import { useT } from "../../lib/i18n";
import { Icon, type IconName } from "../../lib/icons";
import { PageBody, PageHeader } from "./Page";
import { DataCard } from "../ui/Data";
import { Button } from "../ui/Button";

type StepKey = "model" | "goal" | "result";

const STEPS: { key: StepKey; title: string; desc: string; icon: IconName; to: string }[] = [
  { key: "model", title: "", desc: "", icon: "model", to: "/models" },
  { key: "goal", title: "", desc: "", icon: "spark", to: "/conversation" },
  { key: "result", title: "", desc: "", icon: "dashboard", to: "/dashboard" },
];

const STEP_KEYS: Record<StepKey, string> = {
  model: "welcome.steps.model",
  goal: "welcome.steps.goal",
  result: "welcome.steps.result",
};

const STEP_DESC_KEYS: Record<StepKey, string> = {
  model: "welcome.steps.modelDesc",
  goal: "welcome.steps.goalDesc",
  result: "welcome.steps.resultDesc",
};

const EXAMPLE_GOAL_KEYS = [
  "welcome.goal.example1",
  "welcome.goal.example2",
  "welcome.goal.example3",
];

export default function Welcome() {
  const { boot, runs, history, navigate } = useWorkbench();
  const t = useT();
  const [step, setStep] = useState<number>(0);

  const isFirstRun = runs.length === 0 && history.entries.length === 0;
  const mode = boot?.app.modeLabel ?? t("welcome.modeFallback");
  const current = {
    ...STEPS[step],
    title: t(STEP_KEYS[STEPS[step].key]),
    desc: t(STEP_DESC_KEYS[STEPS[step].key]),
  };

  return (
    <>
      <PageHeader
        icon="spark"
        title={t("welcome.title")}
        subtitle={t("welcome.subtitle", { mode })}
      />
      <PageBody>
        <div className="rf-quick-grid" role="tablist" aria-label={t("welcome.tabsAria")}>
          {STEPS.map((entry, index) => (
            <button
              key={entry.key}
              type="button"
              role="tab"
              aria-selected={index === step}
              className={["rf-quick-card", index === step ? "is-active" : ""].filter(Boolean).join(" ")}
              onClick={() => setStep(index)}
            >
              <span className="rf-quick-icon"><Icon name={entry.icon} size={18} /></span>
              <span>{entry.title}</span>
            </button>
          ))}
        </div>

        <div className="rf-spacer-md" />

        <DataCard title={current.title} subtitle={current.desc} icon={current.icon} tone="accent">
          {current.key === "model" ? (
            <p className="rf-empty-note">{t("welcome.modelNote")}</p>
          ) : null}
          {current.key === "goal" ? (
            <div className="rf-quick-grid">
              {EXAMPLE_GOAL_KEYS.map((key) => (
                <button key={key} type="button" className="rf-quick-card" onClick={() => navigate("/conversation")}>
                  <span className="rf-quick-icon"><Icon name="chat" size={18} /></span>
                  <span>{t(key)}</span>
                </button>
              ))}
            </div>
          ) : null}
          {current.key === "result" ? (
            <p className="rf-empty-note">{t("welcome.result.body")}</p>
          ) : null}

          <div className="rf-card-foot">
            <Button variant="primary" icon={step === 0 ? "model" : step === 1 ? "chat" : "dashboard"} onClick={() => navigate(current.to)}>
              {step === 0 ? t("welcome.actions.configModel") : step === 1 ? t("welcome.actions.startGoal") : t("welcome.actions.viewOverview")}
            </Button>
            {step < STEPS.length - 1 ? (
              <Button variant="ghost" icon="chevronRight" onClick={() => setStep((value) => Math.min(STEPS.length - 1, value + 1))}>
                {t("welcome.actions.next")}
              </Button>
            ) : null}
          </div>

          {isFirstRun ? <p className="rf-empty-note">{t("welcome.firstRun")}</p> : null}
        </DataCard>
      </PageBody>
    </>
  );
}
