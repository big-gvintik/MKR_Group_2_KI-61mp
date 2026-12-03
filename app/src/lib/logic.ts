/** Чиста логіка без інтерфейсу: вердикт, групування тривог, історія. */
import { SCAN_CLASS } from "./classes";
import type { Flow, ScanAlert } from "./types";

export type Verdict = "normal" | "suspicious" | "threat";
export type Sensitivity = "low" | "medium" | "high";

/** Мінімальна ймовірність атаки, з якої з'єднання вважається загрозою. */
export const THRESHOLD: Record<Sensitivity, number> = { low: 0.9, medium: 0.7, high: 0 };

export const attackProbability = (f: Flow) => 1 - f.probs[0];

export function verdict(f: Flow, sensitivity: Sensitivity): Verdict {
  if (f.class === 0) return "normal";
  return attackProbability(f) >= THRESHOLD[sensitivity] ? "threat" : "suspicious";
}

export interface Incident {
  key: string; class: number; src: string; dst: string;
  count: number; first: number; last: number; maxP: number; ports: Set<number>; byRule: boolean;
}

const MAX_INCIDENTS = 300;

function upsert(map: Map<string, Incident>, cls: number, src: string, dst: string, ts: number): Incident {
  const key = `${cls}|${src}|${dst}`;
  let i = map.get(key);
  if (!i) {
    if (map.size >= MAX_INCIDENTS) map.delete([...map.values()].reduce((a, b) => (b.last < a.last ? b : a)).key);
    i = { key, class: cls, src, dst, count: 0, first: ts, last: ts, maxP: 0, ports: new Set(), byRule: false };
    map.set(key, i);
  }
  i.last = Math.max(i.last, ts);
  return i;
}

/** Об'єднує загрози одного типу між тими самими адресами в один інцидент. */
export function addThreat(map: Map<string, Incident>, f: Flow): void {
  const i = upsert(map, f.class, f.src, f.dst, f.ts);
  i.count += 1;
  i.maxP = Math.max(i.maxP, attackProbability(f));
  i.ports.add(f.dstPort);
}

/** Масові за природою атаки (DoS, DDoS, сканування, підбір) одним з'єднанням не підтверджуються. */
const MASS_CLASSES = new Set([1, 2, 3, 4]);
const MASS_MIN_FLOWS = 3;
export const isConfirmed = (i: Incident) => i.byRule || !MASS_CLASSES.has(i.class) || i.count >= MASS_MIN_FLOWS;

export function addScan(map: Map<string, Incident>, s: ScanAlert): void {
  upsert(map, SCAN_CLASS, s.src, s.dst, s.ts).byRule = true;
}

export interface Second { t: number; normal: number; suspicious: number; threat: number }
export const HISTORY_SECONDS = 90;

/** Додає з'єднання до посекундної історії; пропущені секунди заповнюються нулями. */
export function pushHistory(history: Second[], now: number, counts: Omit<Second, "t">): Second[] {
  const t = Math.floor(now / 1000);
  const out = history.slice();
  const last = out.at(-1);
  for (let s = last ? Math.max(last.t + 1, t - HISTORY_SECONDS) : t; s <= t; s++) out.push({ t: s, normal: 0, suspicious: 0, threat: 0 });
  const cur = { ...out[out.length - 1] };
  cur.normal += counts.normal;
  cur.suspicious += counts.suspicious;
  cur.threat += counts.threat;
  out[out.length - 1] = cur;
  return out.slice(-HISTORY_SECONDS);
}

/** Клітинка CSV: лапки за потреби й захист від формул у табличних редакторах. */
export function csvCell(v: string | number): string {
  let s = String(v);
  if (typeof v === "string" && /^[=+\-@]/.test(s)) s = "'" + s;
  return /[",;\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}
