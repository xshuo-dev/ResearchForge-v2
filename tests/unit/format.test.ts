import { describe, expect, it, vi, afterEach } from "vitest";

import {
  EVENT_TONE,
  STATE_LABEL,
  eventTone,
  formatBytes,
  formatClock,
  formatTime,
  payloadText,
  relativeTime,
  stateLabel,
  stateTone,
} from "@rf/workbench-ui/src/lib/format";

afterEach(() => {
  vi.useRealTimers();
});

describe("formatBytes", () => {
  it("renders zero and invalid sizes as 0 B", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(-1)).toBe("0 B");
    expect(formatBytes(Number.NaN)).toBe("0 B");
    expect(formatBytes(Number.POSITIVE_INFINITY)).toBe("0 B");
  });

  it("keeps bytes exact and rounds large values", () => {
    expect(formatBytes(1)).toBe("1 B");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(1024 * 1024 * 1024)).toBe("1.0 GB");
    // >= 100 in the chosen unit rounds to a whole number (see the next test).
    expect(formatBytes(999_999)).toBe("977 KB");
    expect(formatBytes(999_999_999)).toBe("954 MB");
  });

  it("rounds values above 100 to a whole number", () => {
    expect(formatBytes(100 * 1024)).toBe("100 KB");
    expect(formatBytes(1234 * 1024)).toBe("1.2 MB");
  });
});

describe("relativeTime", () => {
  it("labels recent, minute, hour and day deltas in Chinese", () => {
    const now = 1_700_000_000_000;
    vi.setSystemTime(now);
    expect(relativeTime(now)).toBe("刚刚");
    expect(relativeTime(now - 30_000)).toBe("刚刚");
    expect(relativeTime(now - 5 * 60_000)).toBe("5 分钟前");
    expect(relativeTime(now - 2 * 3_600_000)).toBe("2 小时前");
    expect(relativeTime(now - 3 * 86_400_000)).toBe("3 天前");
  });
});

describe("formatClock / formatTime", () => {
  it("extracts the time part of an ISO timestamp", () => {
    expect(formatClock("2026-12-07T15:04:05.000Z")).toBe("15:04:05");
    expect(formatClock("")).toBe("—");
    expect(formatClock("yesterday")).toBe("yesterday");
  });

  it("formats epoch milliseconds as a local date time", () => {
    // Build the expectation from the same epoch in local time so the test
    // does not depend on the machine's timezone.
    const epoch = Date.UTC(2026, 11, 7, 15, 4, 5);
    const date = new Date(epoch);
    const pad = (n: number) => String(n).padStart(2, "0");
    const out = formatTime(epoch);
    expect(out).toBe(
      `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
        date.getHours(),
      )}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`,
    );
    expect(formatTime(null)).toBe("—");
    expect(formatTime(0)).toBe("—");
    expect(formatTime(undefined)).toBe("—");
  });
});

describe("stateLabel / stateTone", () => {
  it("maps the known lifecycle states to Chinese labels", () => {
    expect(stateLabel("completed")).toBe("已完成");
    expect(stateLabel("failed")).toBe("失败");
    expect(stateLabel("failed_cancellation")).toBe("取消失败");
    expect(stateLabel("cancelled")).toBe("已取消");
    expect(stateLabel("paused")).toBe("已暂停");
    expect(stateLabel("running")).toBe("记录中");
    expect(stateLabel("unknown")).toBe("未知");
    expect(stateLabel("whatever")).toBe("whatever");
  });

  it("localises labels through the dictionary", () => {
    expect(stateLabel("completed", "en")).toBe("Completed");
    expect(stateLabel("running", "en")).toBe("Recording");
    expect(stateLabel("unknown", "en")).toBe("Unknown");
  });

  it("localises relative times", () => {
    expect(relativeTime(Date.now() - 5_000, "en")).toBe("just now");
    expect(relativeTime(Date.now() - 5 * 60_000, "en")).toMatch(/min ago$/);
    expect(relativeTime(Date.now() - 3 * 3_600_000, "en")).toMatch(/h ago$/);
    expect(relativeTime(Date.now() - 2 * 86_400_000, "en")).toMatch(/d ago$/);
  });

  it("colours every state with a semantic tone", () => {
    expect(stateTone("completed")).toBe("ok");
    expect(stateTone("failed")).toBe("bad");
    expect(stateTone("failed_cancellation")).toBe("bad");
    expect(stateTone("cancelled")).toBe("warn");
    expect(stateTone("paused")).toBe("warn");
    expect(stateTone("running")).toBe("info");
    expect(stateTone("unknown")).toBe("mute");
    expect(stateTone("")).toBe("mute");
  });

  it("keeps the label and tone tables aligned", () => {
    expect(Object.keys(STATE_LABEL).sort()).toEqual(
      ["cancelled", "completed", "failed", "failed_cancellation", "paused", "running", "unknown"].sort(),
    );
  });
});

describe("eventTone", () => {
  it("maps the event dictionary and falls back to mute", () => {
    expect(eventTone("task.created")).toBe("mute");
    expect(eventTone("task.started")).toBe("info");
    expect(eventTone("task.input")).toBe("accent");
    expect(eventTone("tool.error")).toBe("bad");
    expect(eventTone("approval.requested")).toBe("warn");
    expect(eventTone("approval.granted")).toBe("ok");
    expect(eventTone("token.usage")).toBe("mute");
    expect(eventTone("not.a.event")).toBe("mute");
  });

  it("exposes the full event dictionary through EVENT_TONE", () => {
    expect(Object.keys(EVENT_TONE)).toContain("task.completed");
    expect(EVENT_TONE["task.completed"]).toBe("ok");
  });
});

describe("payloadText", () => {
  it("prefers strings, stringifies objects and skips nullish values", () => {
    expect(payloadText({ text: "hi" }, "text")).toBe("hi");
    expect(payloadText({ count: 3 }, "count")).toBe("3");
    expect(payloadText({ rows: [1, 2] }, "rows")).toBe("[1,2]");
    expect(payloadText({}, "missing")).toBe("");
    expect(payloadText({ flag: null }, "flag")).toBe("");
    expect(payloadText({ flag: undefined }, "flag")).toBe("");
  });
});
