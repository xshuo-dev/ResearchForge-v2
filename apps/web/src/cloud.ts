/**
 * Browser client for the ResearchForge control plane (P5-09).
 *
 * The cookie is HttpOnly, so the browser cannot read it: every request just sets
 * `credentials: "include"` and the double-submit CSRF header from the readable
 * companion cookie. Base URL comes from the build environment, never from user input.
 */

import type {
  CloudApi,
  CloudBudget,
  CloudDevice,
  CloudOrder,
  CloudOverview,
  CloudPlan,
  CloudTransition,
  CloudWorkspace,
} from "@rf/workbench-ui";

// The build sets `window.__RF_CLOUD_URL__`; nothing user-controlled is read here.
const BASE =
  (typeof window !== "undefined" && (window as { __RF_CLOUD_URL__?: string }).__RF_CLOUD_URL__) ||
  (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost"
    ? `${window.location.protocol}//${window.location.hostname}:8787`
    : `${window.location.protocol}//${window.location.host}`);

function csrfToken(): string {
  const match = /(?:^|;\s*)rf_csrf=([^;]+)/.exec(document.cookie);
  return match ? decodeURIComponent(match[1]) : "";
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  if (body !== undefined) headers["content-type"] = "application/json";
  if (method !== "GET") headers["x-rf-csrf"] = csrfToken();
  const response = await fetch(`${BASE}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  const payload = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const message = payload?.error?.message ?? response.statusText;
    throw new Error(`${response.status} ${message}`);
  }
  return payload as T;
}

async function session() {
  try {
    const body = await call<{ userId: string; email: string; workspaces: CloudWorkspace[] }>(
      "GET",
      "/v1/auth/session",
    );
    return body;
  } catch (error) {
    if (String(error).startsWith("401")) return null;
    throw error;
  }
}

export const cloudClient: CloudApi = {
  session,
  async login(email, password) {
    await call("POST", "/v1/auth/login", { email, password });
  },
  async logout() {
    await call("POST", "/v1/auth/logout");
  },
  async workspaces() {
    const body = await call<{ workspaces: CloudWorkspace[] }>("GET", "/v1/workspaces");
    return body.workspaces;
  },
  async devices(workspaceId) {
    const body = await call<{ devices: CloudDevice[] }>(
      "GET",
      `/v1/devices?workspaceId=${encodeURIComponent(workspaceId)}`,
    );
    return body.devices;
  },
  async approveDevice(workspaceId, deviceId) {
    await call("POST", `/v1/devices/${encodeURIComponent(deviceId)}/approve?workspaceId=${encodeURIComponent(workspaceId)}`);
  },
  async revokeDevice(workspaceId, deviceId) {
    await call("POST", `/v1/devices/${encodeURIComponent(deviceId)}/revoke?workspaceId=${encodeURIComponent(workspaceId)}`);
  },
  async budget(workspaceId) {
    const body = await call<{ budget: CloudBudget }>(
      "GET",
      `/v1/gateway/usage?workspaceId=${encodeURIComponent(workspaceId)}`,
    );
    return body.budget;
  },
  async plans() {
    const body = await call<{ plans: CloudPlan[] }>("GET", "/v1/billing/plans");
    return body.plans;
  },
  async billingOverview(workspaceId) {
    return call<CloudOverview>("GET", `/v1/billing/overview?workspaceId=${encodeURIComponent(workspaceId)}`);
  },
  async previewSubscription(workspaceId, planId) {
    return call<CloudTransition>("POST", "/v1/billing/subscription/preview", { workspaceId, planId });
  },
  async orders(workspaceId) {
    const body = await call<{ orders: CloudOrder[] }>(
      "GET",
      `/v1/billing/orders?workspaceId=${encodeURIComponent(workspaceId)}`,
    );
    return body.orders;
  },
  async createOrder(workspaceId, planId) {
    return call<CloudOrder>("POST", "/v1/billing/orders", { workspaceId, planId });
  },
  async checkout(workspaceId, orderId) {
    return call<{ checkoutUrl: string; provider: string; sandbox: boolean }>(
      "POST",
      `/v1/billing/orders/${encodeURIComponent(orderId)}/checkout`,
      { workspaceId },
    );
  },
};
