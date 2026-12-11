import { describe, expect, it } from "vitest";

import { pageCovering, pageHeights } from "@rf/workbench-ui/src/components/PdfContinuousView";

// Three pages: two portrait (612x792) and one landscape (792x612), so the maths has to
// cope with pages that are not all the same shape.
const SIZES = [
  { width: 612, height: 792 },
  { width: 612, height: 792 },
  { width: 792, height: 612 },
];

describe("pageHeights", () => {
  it("stacks pages top to bottom, each offset by the pages and gaps above it", () => {
    const layout = pageHeights(SIZES, 1);
    expect(layout.map((box) => box.index)).toEqual([1, 2, 3]);
    expect(layout[0].top).toBe(14);
    expect(layout[1].top).toBe(14 + 792 + 14);
    expect(layout[2].top).toBe(14 + 792 + 14 + 792 + 14);
  });

  it("scales width and height together, so the aspect ratio never changes", () => {
    const layout = pageHeights(SIZES, 1.3);
    expect(layout[0].width).toBeCloseTo(612 * 1.3, 6);
    expect(layout[0].height).toBeCloseTo(792 * 1.3, 6);
    expect(layout[2].width).toBeCloseTo(792 * 1.3, 6);
    expect(layout[2].height).toBeCloseTo(612 * 1.3, 6);
  });

  it("places a zoomed page further down because the pages above it grew", () => {
    const atOne = pageHeights(SIZES, 1);
    const atTwo = pageHeights(SIZES, 2);
    expect(atTwo[2].top).toBeGreaterThan(atOne[2].top);
    // A single-page document has the same top at any zoom.
    expect(pageHeights([SIZES[0]], 2)[0].top).toBe(pageHeights([SIZES[0]], 1)[0].top);
  });

  it("returns nothing for an empty document instead of throwing", () => {
    expect(pageHeights([], 1)).toEqual([]);
  });
});

describe("pageCovering", () => {
  const layout = pageHeights(SIZES, 1);

  it("returns the page whose box contains the anchor", () => {
    expect(pageCovering(layout, 14)).toBe(1);
    expect(pageCovering(layout, 14 + 400)).toBe(1);
    // The gap between pages belongs to neither; just inside page 2 it is page 2.
    expect(pageCovering(layout, layout[1].top + 7)).toBe(2);
    expect(pageCovering(layout, layout[2].top + 1)).toBe(3);
  });

  it("treats the boundary between two pages as the later one", () => {
    const boundary = layout[1].top;
    expect(pageCovering(layout, boundary)).toBe(2);
  });

  it("falls back to the first page above the document and the last page below it", () => {
    expect(pageCovering(layout, -500)).toBe(1);
    // Far below the last page no box covers the anchor; the reader keeps page 1
    // rather than reporting a page that does not exist.
    expect(pageCovering(layout, layout[2].top + 10_000)).toBe(1);
  });

  it("keeps working on a landscape page, which is shorter than the others", () => {
    const anchor = layout[2].top + 300;
    expect(pageCovering(layout, anchor)).toBe(3);
  });

  it("returns 1 for an empty layout", () => {
    expect(pageCovering([], 100)).toBe(1);
  });
});
