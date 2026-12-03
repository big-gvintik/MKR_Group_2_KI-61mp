import { describe, expect, it } from "vitest";
import { isConfirmed, addScan, addThreat, csvCell, HISTORY_SECONDS, pushHistory, verdict, type Incident } from "./logic";
import type { Flow } from "./types";

const flow = (cls: number, pBenign: number, o: Partial<Flow> = {}): Flow => ({
  id: 1, ts: 1000, src: "a", dst: "b", srcPort: 5, dstPort: 80, protocol: 6, packets: 1, bytes: 1, durationMs: 1,
  class: cls, probs: [pBenign, 0, 0, 0, 0, 0, 0, 0], truth: null, ...o,
});

describe("verdict", () => {
  it("залежить від класу й чутливості", () => {
    expect(verdict(flow(0, 0.4), "high")).toBe("normal");
    expect(verdict(flow(1, 0.4), "medium")).toBe("suspicious");
    expect(verdict(flow(1, 0.4), "high")).toBe("threat");
    expect(verdict(flow(1, 0.2), "medium")).toBe("threat");
    expect(verdict(flow(1, 0.2), "low")).toBe("suspicious");
  });
});

describe("інциденти", () => {
  it("групує за типом і парою адрес", () => {
    const m = new Map<string, Incident>();
    addThreat(m, flow(3, 0.1, { dstPort: 21 }));
    addThreat(m, flow(3, 0.05, { dstPort: 22, ts: 5000 }));
    addThreat(m, flow(1, 0.1));
    addScan(m, { src: "a", dst: "b", ports: 100, ts: 6000 });
    expect(m.size).toBe(2);
    const i = m.get("3|a|b")!;
    expect([i.count, i.ports.size, i.byRule, i.last]).toEqual([2, 2, true, 6000]);
    expect(i.maxP).toBeCloseTo(0.95);
  });
  it("одиничне з'єднання не підтверджує масову атаку", () => {
    const m = new Map<string, Incident>();
    addThreat(m, flow(1, 0.1));
    expect(isConfirmed(m.get("1|a|b")!)).toBe(false);
    addThreat(m, flow(1, 0.1));
    addThreat(m, flow(1, 0.1));
    expect(isConfirmed(m.get("1|a|b")!)).toBe(true);
    addThreat(m, flow(6, 0.1));
    expect(isConfirmed(m.get("6|a|b")!)).toBe(true);
  });
  it("кількість обмежена", () => {
    const m = new Map<string, Incident>();
    for (let k = 0; k < 400; k++) addThreat(m, flow(1, 0, { src: `s${k}`, ts: k }));
    expect(m.size).toBe(300);
    expect(m.has("1|s0|b")).toBe(false);
  });
});

describe("історія", () => {
  it("заповнює паузи й обмежує довжину", () => {
    const one = { normal: 1, suspicious: 0, threat: 0 };
    let h = pushHistory([], 1000, one);
    h = pushHistory(h, 1500, one);
    expect(h).toEqual([{ t: 1, normal: 2, suspicious: 0, threat: 0 }]);
    h = pushHistory(h, 4000, one);
    expect(h.map((s) => s.normal)).toEqual([2, 0, 0, 1]);
    expect(pushHistory(h, 1e9, one).length).toBe(HISTORY_SECONDS);
  });
});

it("CSV екранує роздільники й формули", () => {
  expect(csvCell('a;"b"')).toBe('"a;""b"""');
  expect(csvCell("=1+1")).toBe("'=1+1");
  expect(csvCell(-5)).toBe("-5");
});
