import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { navigate, readHash, readQueryParam, setQueryParam, splitPath, subscribeRoute } from "@rf/workbench-ui/src/lib/router";

interface StubLocation {
  hash: string;
}

interface StubHistory {
  replaceState: (state: unknown, title: string, url: string) => void;
}

// Mirrors the browser contract: the router reads and writes
// window.location.hash, so the stub must expose location, not a bare hash.
interface StubWindow {
  location: StubLocation;
  addEventListener: (type: string, handler: () => void) => void;
  removeEventListener: (type: string, handler: () => void) => void;
  history: StubHistory;
}

let listeners: Record<string, Array<() => void>> = {};

function installWindow(hash: string): StubWindow {
  let current = hash;
  const location: StubLocation = {
    get hash() {
      return current;
    },
    set hash(value: string) {
      // Browsers prepend '#' when you assign location.hash; mirror that.
      current = value.startsWith("#") ? value : `#${value}`;
    },
  };
  const win: StubWindow & { hash: string } = {
    location,
    get hash() {
      return current;
    },
    set hash(value: string) {
      // Browsers prepend '#' when you assign location.hash; mirror that.
      current = value.startsWith("#") ? value : `#${value}`;
    },
    addEventListener(type, handler) {
      listeners[type] = listeners[type] ?? [];
      listeners[type].push(handler);
    },
    removeEventListener(type, handler) {
      listeners[type] = (listeners[type] ?? []).filter((item) => item !== handler);
    },
    history: { replaceState: () => {} },
  };
  (globalThis as Record<string, unknown>).window = win;
  return win;
}

function fireHashChange() {
  for (const handler of listeners["hashchange"] ?? []) handler();
}

beforeEach(() => {
  listeners = {};
});

afterEach(() => {
  delete (globalThis as Record<string, unknown>).window;
});

describe("readHash", () => {
  it("normalises the hash to a leading slash", () => {
    installWindow("#/dashboard");
    expect(readHash()).toBe("/dashboard");
    installWindow("#dashboard");
    expect(readHash()).toBe("/dashboard");
    installWindow("");
    expect(readHash()).toBe("/");
    installWindow("#/");
    expect(readHash()).toBe("/");
    installWindow("#/a/b");
    expect(readHash()).toBe("/a/b");
  });

  it("returns / when window is unavailable", () => {
    delete (globalThis as Record<string, unknown>).window;
    expect(readHash()).toBe("/");
  });
});

describe("navigate", () => {
  it("writes a clean hash without a duplicate leading slash", () => {
    const win = installWindow("#/dashboard");
    win.history.replaceState = () => {
      throw new Error("should not replace state");
    };
    navigate("/evidence");
    expect(win.hash).toBe("#/evidence");
  });

  it("does nothing when the target equals the current route", () => {
    const win = installWindow("#/evidence");
    navigate("/evidence");
    expect(win.hash).toBe("#/evidence");
  });

  it("prefixes a bare path with a slash", () => {
    installWindow("");
    navigate("dashboard");
    expect(readHash()).toBe("/dashboard");
  });
});

describe("splitPath", () => {
  it("drops empty segments", () => {
    expect(splitPath("/")).toEqual([]);
    expect(splitPath("/a/b")).toEqual(["a", "b"]);
    expect(splitPath("///a//b///")).toEqual(["a", "b"]);
  });
});

describe("readQueryParam", () => {
  it("reads and trims query parameters from the hash", () => {
    installWindow("#/evidence?project=abc");
    expect(readQueryParam("project")).toBe("abc");
    installWindow("#/evidence?project=%20");
    expect(readQueryParam("project")).toBeNull();
    installWindow("#/evidence?project=abc&view=graph");
    expect(readQueryParam("view")).toBe("graph");
    installWindow("#/evidence");
    expect(readQueryParam("project")).toBeNull();
    installWindow("#/evidence?");
    expect(readQueryParam("project")).toBeNull();
  });
});

describe("setQueryParam", () => {
  it("adds, updates and removes a parameter without touching the path", async () => {
    const win = installWindow("#/evidence?project=abc");
    const states: string[] = [];
    win.history.replaceState = (_state, _title, url) => {
      states.push(url);
      win.hash = url.replace(/^#/, "");
    };

    setQueryParam("project", "xyz");
    expect(win.hash).toBe("#/evidence?project=xyz");
    expect(states).toEqual(["#/evidence?project=xyz"]);

    setQueryParam("view", "graph");
    expect(win.hash).toBe("#/evidence?project=xyz&view=graph");

    setQueryParam("view", "");
    expect(win.hash).toBe("#/evidence?project=xyz");
  });

  it("is a no-op when the value already matches", () => {
    const win = installWindow("#/evidence?project=abc");
    const before = win.hash;
    setQueryParam("project", "abc");
    expect(win.hash).toBe(before);
  });

  it("drops the query string entirely when the last parameter is removed", () => {
    const win = installWindow("#/evidence?project=abc");
    win.history.replaceState = (_state, _title, url) => {
      win.hash = url.replace(/^#/, "");
    };
    setQueryParam("project", "");
    expect(win.hash).toBe("#/evidence");
  });

  it("seeds a query on a bare route", () => {
    const win = installWindow("");
    win.history.replaceState = (_state, _title, url) => {
      win.hash = url.replace(/^#/, "");
    };
    setQueryParam("project", "abc");
    // Browsers keep the '#' in location.hash after replaceState; the bare
    // route seeds as "#/?project=abc", matching the adds/updates test above.
    expect(win.hash).toBe("#/?project=abc");
  });
});

describe("subscribeRoute", () => {
  it("delivers the normalised route and unsubscribes cleanly", () => {
    installWindow("#/dashboard");
    const seen: string[] = [];
    const off = subscribeRoute((path) => seen.push(path));
    fireHashChange();
    expect(seen).toEqual(["/dashboard"]);
    off();
    fireHashChange();
    expect(seen).toEqual(["/dashboard"]);
  });
});
