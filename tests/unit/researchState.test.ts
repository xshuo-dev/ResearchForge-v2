import { describe, expect, it } from "vitest";

import type { ResearchRun } from "@rf/contracts";
import { badgeTone, runState, tone } from "@rf/workbench-ui/src/lib/researchState";

function run(partial: Partial<ResearchRun>): ResearchRun {
  return {
    runId: "run-1",
    projectId: "p1",
    title: "t",
    degree: "undergraduate",
    steps: [],
    ...partial,
  } as ResearchRun;
}

describe("tone", () => {
  it("maps every known status to its CSS tone class", () => {
    expect(tone("done")).toBe("tone-ok");
    expect(tone("approved")).toBe("tone-ok");
    expect(tone("pass")).toBe("tone-ok");
    expect(tone("ok")).toBe("tone-ok");
    expect(tone("supported")).toBe("tone-ok");
    expect(tone("failed")).toBe("tone-bad");
    expect(tone("rejected")).toBe("tone-bad");
    expect(tone("mismatch")).toBe("tone-bad");
    expect(tone("unsupported")).toBe("tone-bad");
    expect(tone("waiting")).toBe("tone-warn");
    expect(tone("partial")).toBe("tone-warn");
    expect(tone("needs_review")).toBe("tone-warn");
    expect(tone("running")).toBe("tone-warn");
    expect(tone("queued")).toBe("tone-warn");
    expect(tone("pending")).toBe("tone-warn");
    expect(tone("in_progress")).toBe("tone-warn");
    expect(tone("active")).toBe("tone-warn");
    expect(tone("cancelled")).toBe("tone-muted");
    expect(tone("canceled")).toBe("tone-muted");
    expect(tone("skipped")).toBe("tone-muted");
    expect(tone("idle")).toBe("tone-muted");
  });

  it("returns an empty class for unknown statuses", () => {
    expect(tone("")).toBe("");
    expect(tone("teleported")).toBe("");
    expect(tone("DONE")).toBe("");
  });
});

describe("badgeTone", () => {
  it("converts the tone classes to semantic badge tones", () => {
    expect(badgeTone("done")).toBe("ok");
    expect(badgeTone("failed")).toBe("bad");
    expect(badgeTone("waiting")).toBe("warn");
    expect(badgeTone("cancelled")).toBe("mute");
    expect(badgeTone("skipped")).toBe("mute");
    expect(badgeTone("running")).toBe("warn");
    expect(badgeTone("unknown-status")).toBe("mute");
  });
});

describe("runState", () => {
  it("reports 未开始 for a missing run", () => {
    expect(runState(null)).toEqual({ label: "未开始", tone: "mute" });
  });

  it("reports 等待审核 while a human decision is pending", () => {
    expect(runState(run({ waiting: true }))).toEqual({ label: "等待审核", tone: "warn" });
  });

  it("reports the operator decision over everything else", () => {
    expect(runState(run({ decision: "approved" }))).toEqual({ label: "已批准", tone: "ok" });
    expect(runState(run({ decision: "rejected" }))).toEqual({ label: "已拒绝", tone: "bad" });
  });

  it("reports 已完成 only when every step reached a terminal status", () => {
    const finished = run({ steps: [{ stage: "s1", status: "done" }, { stage: "s2", status: "pass" }] });
    expect(runState(finished)).toEqual({ label: "已完成", tone: "ok" });

    // mixed terminal statuses still count as finished
    const mixed = run({ steps: [{ stage: "s1", status: "skipped" }, { stage: "s2", status: "failed" }] });
    expect(runState(mixed)).toEqual({ label: "已完成", tone: "ok" });
  });

  it("reports 运行中 while any step is still in flight", () => {
    const inFlight = run({ steps: [{ stage: "s1", status: "done" }, { stage: "s2", status: "running" }] });
    expect(runState(inFlight)).toEqual({ label: "运行中", tone: "warn" });

    const empty = run({ steps: [] });
    expect(runState(empty)).toEqual({ label: "运行中", tone: "warn" });
  });
});
