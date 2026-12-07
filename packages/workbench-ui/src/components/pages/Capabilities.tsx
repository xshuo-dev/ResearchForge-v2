/**
 * Research Capability Center (P4).
 *
 * Lists the capabilities the registry declares, shows the full declaration for each
 * (schema, provider, execution mode, timeout, retry, permission, cost, validation rules)
 * and executes a capability against the real backend. The form fields are derived from
 * each capability's own `inputSchema`, so the page never hard-codes a capability's shape
 * and the UI cannot show a capability that the sidecar does not actually offer.
 */
import { useMemo, useState } from "react";

import type { ResearchCapability, ResearchCapabilityList } from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { PageBody, PageHeader, LiveGuard, SectionTitle } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge } from "../ui/Data";
import { Button } from "../ui/Button";
import { Field, Input } from "../ui/Form";
import { useT } from "../../lib/i18n";

const MODE_TONE: Record<string, "ok" | "accent" | "warn"> = {
  deterministic: "ok",
  network: "warn",
  model: "accent",
  sandboxed: "ok",
};


/** A capability's required inputs become one form control, in declaration order. */
function inputsFor(capability: ResearchCapability): string[] {
  const required = capability.inputSchema?.required;
  return Array.isArray(required) ? (required as string[]) : [];
}

export default function Capabilities() {
  const { live, notify } = useWorkbench();
  const t = useT();
  const listing = useAsync<ResearchCapabilityList>(
    () => (live ? live.listCapabilities() : Promise.resolve<ResearchCapabilityList>({ capabilities: [], count: 0 })),
    [Boolean(live)],
  );
  const [selectedId, setSelectedId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const capabilities = useMemo(() => listing.data?.capabilities ?? [], [listing.data]);
  const selected = useMemo(
    () => capabilities.find((item) => item.capabilityId === selectedId) ?? null,
    [capabilities, selectedId],
  );

  const selectCapability = (id: string) => {
    setSelectedId(id);
    setResult("");
    setError(null);
    setValues({});
  };

  const run = async () => {
    if (!live || !selected) return;
    setRunning(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {};
      for (const key of inputsFor(selected)) {
        payload[key] = values[key] ?? "";
      }
      const out = await live.executeCapability(selected.capabilityId, payload);
      setResult(JSON.stringify(out.result, null, 2));
      notify({ tone: "ok", title: t("cap.executed"), message: selected.capabilityId });
    } catch (cause) {
      setError(live.errorMessage(cause));
      setResult("");
      notify({ tone: "bad", title: t("cap.executionFailed"), message: live.errorMessage(cause) });
    } finally {
      setRunning(false);
    }
  };

  return (
    <>
      <PageHeader icon="shield" title={t("cap.title")} subtitle={t("cap.subtitle")} />
      <PageBody>
        <LiveGuard live={Boolean(live)} title={t("cap.needLocalRuntime")} message={t("cap.needLocalRuntimeMsg")} />
        {listing.error ? (
          <ErrorState message={listing.error} onRetry={() => listing.reload()} />
        ) : listing.loading ? (
          <LoadingState />
        ) : capabilities.length === 0 ? (
              <EmptyState title={t("cap.noCapabilitiesTitle")} message={t("cap.noCapabilitiesMsg")} />
        ) : (
          <div className="rf-grid-2">
            <DataCard title={t("cap.registered")} icon="grid" subtitle={t("cap.registeredSub", { count: capabilities.length })}>
              {capabilities.map((capability) => (
                <button
                  key={capability.capabilityId}
                  type="button"
                  className={`rf-cap-item ${selectedId === capability.capabilityId ? "is-selected" : ""}`}
                  onClick={() => selectCapability(capability.capabilityId)}
                >
                  <span className="rf-cap-name">{capability.capabilityName}</span>
                  <span className="rf-cap-id">{capability.capabilityId}</span>
                  <StatusBadge
                    tone={MODE_TONE[capability.executionMode] ?? "accent"}
                    label={t("cap.mode" + (capability.executionMode === "deterministic" ? "Deterministic" : capability.executionMode === "network" ? "Network" : capability.executionMode === "model" ? "Model" : capability.executionMode === "sandboxed" ? "Sandboxed" : "Unknown"))} 
                  />
                </button>
              ))}
            </DataCard>

            <DataCard title={t("cap.declaration")} icon="shield" subtitle={t("cap.declarationSub")}>
              {selected ? (
                <>
                  <div className="rf-cap-head">
                    <strong>{selected.capabilityName}</strong>
                    <span className="rf-muted">{selected.capabilityId}</span>
                  </div>
                  <p className="rf-cap-desc">{selected.description}</p>
                  <div className="rf-meta-grid">
                    <div><span className="rf-meta-label">{t("cap.provider")}</span><span className="rf-meta-value">{selected.provider}</span></div>
                    <div><span className="rf-meta-label">{t("cap.executionMode")}</span><span className="rf-meta-value">{t("cap.mode" + (selected.executionMode === "deterministic" ? "Deterministic" : selected.executionMode === "network" ? "Network" : selected.executionMode === "model" ? "Model" : selected.executionMode === "sandboxed" ? "Sandboxed" : "Unknown"))}</span></div>
                    <div><span className="rf-meta-label">{t("cap.timeout")}</span><span className="rf-meta-value">{selected.timeout}s</span></div>
                    <div><span className="rf-meta-label">{t("cap.permission")}</span><span className="rf-meta-value">{selected.permission}</span></div>
                    <div><span className="rf-meta-label">{t("cap.retry")}</span><span className="rf-meta-value">{String(selected.retryPolicy.max_attempts ?? "1")} {t("cap.retrySuffix")}</span></div>
                    <div><span className="rf-meta-label">{t("cap.cost")}</span><span className="rf-meta-value">{String(selected.costPolicy.cost_type ?? "—")}</span></div>
                  </div>
                  {selected.validationRules.length > 0 && (
                    <SectionTitle title={t("cap.validationRules")} hint={t("cap.validationRulesHint")} />
                  )}
                  {selected.validationRules.map((rule) => (
                    <div key={rule} className="rf-rule">{rule}</div>
                  ))}
                </>
              ) : (
                <EmptyState title={t("cap.selectCapability")} message={t("cap.selectCapabilityMsg")} />
              )}
            </DataCard>

            <DataCard title={t("cap.execution")} icon="play" subtitle={t("cap.executionSub")}>
              {selected ? (
                <>
                  {inputsFor(selected).map((key) => (
                    <Field key={key} label={key} required>
                      <Input
                        value={values[key] ?? ""}
                        onChange={(event) => setValues((prev) => ({ ...prev, [key]: event.target.value }))}
                        placeholder={t("cap.inputPlaceholder", { key })}
                      />
                    </Field>
                  ))}
                  <Button icon="play" variant="primary" onClick={() => void run()} loading={running} disabled={running}>
                    {t("cap.execute", { name: selected.capabilityName })}
                  </Button>
                </>
              ) : (
                <EmptyState title={t("cap.selectCapability")} message={t("cap.selectCapabilityLeft")} />
              )}
            </DataCard>

            <DataCard title={t("cap.result")} icon="chart" subtitle={t("cap.resultSub")}>
              {error ? <ErrorState message={error} /> : result ? (
                <pre className="rf-cap-result">{result}</pre>
              ) : (
                <EmptyState title={t("cap.noResultTitle")} message={t("cap.noResultMsg")} />
              )}
            </DataCard>
          </div>
        )}
      </PageBody>
    </>
  );
}
