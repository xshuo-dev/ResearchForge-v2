import { useCallback, useEffect, useMemo, useState } from "react";

import { BrandLogo, BrandMark } from "../components/Brand";
import { Button } from "../components/ui/Button";
import { StatusBadge } from "../components/ui/Data";
import { Input } from "../components/ui/Form";
import { useT } from "../lib/i18n";

/**
 * Cloud console (P5-09).
 *
 * Same visual language as the desktop workbench and the same components live in
 * this package, but every value arrives from the control plane through `api`, so
 * the browser build never reaches a filesystem or a local socket.
 */

export interface CloudWorkspace {
  workspaceId: string;
  name: string;
  role: string;
}

export interface CloudDevice {
  deviceId: string;
  name: string;
  state: string;
  fingerprint: string;
  createdAt?: string;
}

export interface CloudBudget {
  monthlyMicroUsd: number;
  reservedMicroUsd: number;
  spentMicroUsd: number;
  remainingMicroUsd: number;
  requests: number;
  exhausted: boolean;
}

export interface CloudPlan {
  planId: string;
  name: string;
  tier: number;
  monthlyCents: number;
  monthlyCredits: number;
  maxConcurrentTasks: number;
  maxSeats: number;
  gpuAllowed: boolean;
}

export interface CloudOverview {
  workspaceId: string;
  plan: CloudPlan;
  credits: number;
  subscription: { planId: string; state: string; periodEnd?: string | null } | null;
}

export interface CloudTransition {
  direction: string;
  from: string;
  to: string;
  effective: string;
  limitsThatShrink: string[];
  dataDeleted: boolean;
}

export interface CloudOrder {
  orderId: string;
  planId: string;
  amountCents: number;
  currency: string;
  state: string;
  provider: string;
  createdAt?: string;
}

export interface CloudApi {
  session(): Promise<{ userId: string; email: string; workspaces: CloudWorkspace[] } | null>;
  login(email: string, password: string): Promise<void>;
  logout(): Promise<void>;
  workspaces(): Promise<CloudWorkspace[]>;
  devices(workspaceId: string): Promise<CloudDevice[]>;
  /** The desktop asks for a code and shows it; the browser only approves or revokes. */
  approveDevice(workspaceId: string, deviceId: string): Promise<void>;
  revokeDevice(workspaceId: string, deviceId: string): Promise<void>;
  budget(workspaceId: string): Promise<CloudBudget>;
  plans(): Promise<CloudPlan[]>;
  billingOverview(workspaceId: string): Promise<CloudOverview>;
  previewSubscription(workspaceId: string, planId: string): Promise<CloudTransition>;
  orders(workspaceId: string): Promise<CloudOrder[]>;
  createOrder(workspaceId: string, planId: string): Promise<CloudOrder>;
  checkout(workspaceId: string, orderId: string): Promise<{ checkoutUrl: string; provider: string; sandbox: boolean }>;
}

interface Props {
  api: CloudApi;
  title?: string;
}

function money(microUsd: number) {
  return `$${(microUsd / 1_000_000).toFixed(2)}`;
}

function stateClass(state: string) {
  if (state === "approved") return "dot ok";
  if (state === "revoked") return "dot bad";
  return "dot warn";
}

export default function CloudConsole({ api, title = "ResearchForge Cloud" }: Props) {
  const t = useT();
  const [session, setSession] = useState<Awaited<ReturnType<CloudApi["session"]>>>(null);
  const [ready, setReady] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [workspaces, setWorkspaces] = useState<CloudWorkspace[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<string>("");
  const [devices, setDevices] = useState<CloudDevice[]>([]);
  const [budget, setBudget] = useState<CloudBudget | null>(null);
  const [plans, setPlans] = useState<CloudPlan[]>([]);
  const [overview, setOverview] = useState<CloudOverview | null>(null);
  const [orders, setOrders] = useState<CloudOrder[]>([]);
  const [transition, setTransition] = useState<CloudTransition | null>(null);
  const [checkoutUrl, setCheckoutUrl] = useState<string | null>(null);


  const refreshDevices = useCallback(
    async (workspaceId: string) => {
      setDevices(await api.devices(workspaceId));
      setBudget(await api.budget(workspaceId));
    },
    [api],
  );

  const refreshBilling = useCallback(
    async (workspaceId: string) => {
      if (!workspaceId) return;
      const [catalogue, current, history] = await Promise.all([
        api.plans(),
        api.billingOverview(workspaceId),
        api.orders(workspaceId),
      ]);
      setPlans(catalogue);
      setOverview(current);
      setOrders(history);
    },
    [api],
  );

  const choosePlan = async (planId: string) => {
    if (!activeWorkspace) return;
    setError(null);
    setCheckoutUrl(null);
    try {
      setTransition(await api.previewSubscription(activeWorkspace, planId));
    } catch (cause) {
      setError(String(cause));
    }
  };

  const startCheckout = async () => {
    if (!activeWorkspace || !transition) return;
    setBusy(true);
    setError(null);
    try {
      const order = await api.createOrder(activeWorkspace, transition.to);
      const session = await api.checkout(activeWorkspace, order.orderId);
      setCheckoutUrl(session.checkoutUrl);
      await refreshBilling(activeWorkspace);
    } catch (cause) {
      setError(String(cause));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const current = await api.session();
        if (cancelled) return;
        setSession(current);
        if (current) {
          const list = await api.workspaces();
          if (cancelled) return;
          setWorkspaces(list);
          const first = list[0]?.workspaceId ?? "";
          setActiveWorkspace(first);
          if (first) {
            await refreshDevices(first);
            await refreshBilling(first);
          }
        }
      } catch (cause) {
        if (!cancelled) setError(String(cause));
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api, refreshBilling, refreshDevices]);

  const signIn = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(email, password);
      const current = await api.session();
      setSession(current);
      const list = await api.workspaces();
      setWorkspaces(list);
      const first = list[0]?.workspaceId ?? "";
      setActiveWorkspace(first);
      if (first) {
        await refreshDevices(first);
        await refreshBilling(first);
      }
      setPassword("");
    } catch (cause) {
      setError(String(cause));
    } finally {
      setBusy(false);
    }
  };

  const signOut = async () => {
    await api.logout();
    setSession(null);
    setDevices([]);
    setBudget(null);
    setWorkspaces([]);
    setActiveWorkspace("");
    setPlans([]);
    setOverview(null);
    setOrders([]);
    setTransition(null);
    setCheckoutUrl(null);
  };

  const chooseWorkspace = async (workspaceId: string) => {
    setActiveWorkspace(workspaceId);
    setTransition(null);
    setCheckoutUrl(null);
    try {
      await refreshDevices(workspaceId);
      await refreshBilling(workspaceId);
    } catch (cause) {
      setError(String(cause));
    }
  };

  const approve = async (deviceId: string) => {
    if (!activeWorkspace) return;
    try {
      await api.approveDevice(activeWorkspace, deviceId);
      await refreshDevices(activeWorkspace);
    } catch (cause) {
      setError(String(cause));
    }
  };

  const revoke = async (deviceId: string) => {
    if (!activeWorkspace) return;
    try {
      await api.revokeDevice(activeWorkspace, deviceId);
      await refreshDevices(activeWorkspace);
    } catch (cause) {
      setError(String(cause));
    }
  };

  const usedPercent = useMemo(() => {
    if (!budget || budget.monthlyMicroUsd <= 0) return 0;
    return Math.min(100, Math.round(((budget.spentMicroUsd + budget.reservedMicroUsd) / budget.monthlyMicroUsd) * 100));
  }, [budget]);

  return (
    <div className="app-shell cloud-shell">
      <header className="topbar">
        <div className="topbar-left">
          <BrandMark variant="dark" size={22} className="brand-mark" />
          <strong>{title}</strong>
          <span className="topbar-sep">/</span>
          <span className="muted">{t("ck.browserConsole")}</span>
        </div>
        <div className="topbar-right">
          {session ? (
            <>
              <StatusBadge tone="mute" label={session.email} />
              <Button size="sm" variant="ghost" onClick={() => void signOut()}>
                {t("ck.signOut")}
              </Button>
            </>
          ) : (
            <StatusBadge tone="mute" label={t("ck.signedOut")} />
          )}
        </div>
      </header>

      <main className="cloud-main">
        {!ready ? (
          <p className="muted">{t("ck.checkingSession")}</p>
        ) : session ? (
          <>
            <section className="cloud-panel">
              <header>
                <h2>{t("ck.workspaces")}</h2>
                <span className="muted">{t("ck.workspaceCount", { n: workspaces.length })}</span>
              </header>
              <div className="cloud-workspaces">
                {workspaces.map((workspace) => (
                  <Button
                    key={workspace.workspaceId}
                    size="sm"
                    variant={workspace.workspaceId === activeWorkspace ? "primary" : "ghost"}
                    onClick={() => void chooseWorkspace(workspace.workspaceId)}
                  >
                    {workspace.name}
                    <span className="muted"> · {workspace.role}</span>
                  </Button>
                ))}
              </div>
            </section>

            <section className="cloud-panel">
              <header>
                <h2>{t("ck.devices")}</h2>
                <span className="muted">{t("ck.devicesSub")}</span>
              </header>
              <p className="muted">{t("ck.devicesHint")}</p>
              <ul className="cloud-devices">
                {devices.map((device) => (
                  <li key={device.deviceId}>
                    <span className={stateClass(device.state)} />
                    <strong>{device.name}</strong>
                    <span className="muted">{device.state}</span>
                    <code className="muted">{device.fingerprint.slice(0, 12)}…</code>
                    <span className="cloud-actions">
                      {device.state === "pending" ? (
                        <Button size="sm" variant="secondary" onClick={() => void approve(device.deviceId)}>
                          {t("ck.approve")}
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void revoke(device.deviceId)}
                        disabled={device.state === "revoked"}
                      >
                        {t("ck.revoke")}
                      </Button>
                    </span>
                  </li>
                ))}
                {devices.length === 0 ? <li className="muted">{t("ck.noDevices")}</li> : null}
              </ul>
            </section>

            <section className="cloud-panel">
              <header>
                <h2>{t("ck.budget")}</h2>
                <span className="muted">{budget ? t("ck.requestsCount", { n: budget.requests }) : "…"}</span>
              </header>
              {budget ? (
                <>
                  <div className="cloud-meter">
                    <div style={{ width: `${usedPercent}%` }} />
                  </div>
                  <p className="muted">
                    {t("ck.budgetLine", {
                      spent: money(budget.spentMicroUsd),
                      reserved: money(budget.reservedMicroUsd),
                      remaining: money(budget.remainingMicroUsd),
                      limit: money(budget.monthlyMicroUsd),
                    })}
                  </p>
                  {budget.exhausted ? <p className="cloud-warn">{t("ck.budgetExhausted")}</p> : null}
                </>
              ) : (
                <p className="muted">{t("ck.noBudget")}</p>
              )}
            </section>

            <section className="cloud-panel">
              <header>
                <h2>{t("ck.planTitle")}</h2>
                <span className="muted">
                  {overview ? t("ck.planSummary", { plan: overview.plan.name, credits: overview.credits }) : "…"}
                </span>
              </header>
              <ul className="cloud-plans">
                {plans.map((plan) => (
                  <li key={plan.planId} className={overview?.plan.planId === plan.planId ? "is-active" : ""}>
                    <strong>{plan.name}</strong>
                    <span className="muted">
                      {t("ck.planLine", {
                        price: (plan.monthlyCents / 100).toFixed(0),
                        credits: plan.monthlyCredits,
                        concurrency: plan.maxConcurrentTasks,
                        seats: plan.maxSeats,
                      })}
                      {plan.gpuAllowed ? " · GPU" : ""}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void choosePlan(plan.planId)}
                      disabled={overview?.plan.planId === plan.planId}
                    >
                      {overview?.plan.planId === plan.planId ? t("ck.currentPlan") : t("ck.choosePlan")}
                    </Button>
                  </li>
                ))}
                {plans.length === 0 ? <li className="muted">{t("ck.readingPlans")}</li> : null}
              </ul>
              {transition ? (
                <div className="cloud-transition">
                  <p>
                    {transition.direction === "upgrade" ? t("ck.upgradeNow") : t("ck.downgradeLater")}：{transition.from} →{" "}
                    {transition.to}
                  </p>
                  {transition.limitsThatShrink.length > 0 ? (
                    <p className="cloud-warn">
                      {t("ck.limitsShrink", { list: transition.limitsThatShrink.join(", ") })}
                    </p>
                  ) : null}
                  <Button size="sm" variant="primary" onClick={() => void startCheckout()} disabled={busy}>
                    {t("ck.checkout")}
                  </Button>
                </div>
              ) : null}
              {checkoutUrl ? (
                <p className="muted">
                  {t("ck.checkoutUrl")}: <code>{checkoutUrl}</code> · {t("ck.noRealCharge")}
                </p>
              ) : null}
              <ul className="cloud-orders">
                {orders.map((order) => (
                  <li key={order.orderId}>
                    <code className="muted">{order.orderId.slice(0, 8)}</code>
                    <span>{order.planId}</span>
                    <span className="muted">{t("ck.amountYuan", { amount: (order.amountCents / 100).toFixed(2) })}</span>
                    <span className={`dot ${order.state === "paid" ? "ok" : order.state === "failed" ? "bad" : "warn"}`} />
                    <span className="muted">{order.state}</span>
                  </li>
                ))}
                {orders.length === 0 ? <li className="muted">{t("ck.noOrders")}</li> : null}
              </ul>
            </section>
          </>
        ) : (
          <section className="cloud-panel cloud-login">
            <BrandLogo variant="dark" showWordmark size={40} />
            <h2>{t("ck.loginTitle")}</h2>
            <p className="muted">{t("ck.loginHint")}</p>
            <form onSubmit={signIn}>
              <Input
                type="email"
                autoComplete="username"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                aria-label={t("ck.emailLabel")}
                required
              />
              <Input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={t("ck.passwordPlaceholder")}
                aria-label={t("ck.passwordLabel")}
                minLength={10}
                required
              />
              <Button variant="primary" type="submit" loading={busy}>
                {busy ? t("ck.signingIn") : t("ck.signIn")}
              </Button>
            </form>
          </section>
        )}
        {error ? <p className="cloud-error">{error}</p> : null}
      </main>
    </div>
  );
}
