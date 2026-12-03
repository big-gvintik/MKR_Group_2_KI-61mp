import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { CLASSES } from "./classes";
import {
  addScan, addThreat, csvCell, isConfirmed, pushHistory, verdict, type Incident, type Second, type Sensitivity, type Verdict,
} from "./logic";
import type { Ended, Flow, ModelInfo, Network, Tick, UiError } from "./types";

export type Mode = "idle" | "live" | "demo";
export type View = "home" | "flows" | "threats" | "map" | "demo" | "dev" | "settings";
export type Theme = "dark" | "light";

const MAX_FLOWS = 2000;
/** Скільки секунд після останньої загрози стан лишається «небезпека». */
const DANGER_MS = 8000;

interface Saved { theme: Theme; sensitivity: Sensitivity; developer: boolean; device: string | null }
const DEFAULTS: Saved = { theme: "dark", sensitivity: "medium", developer: false, device: null };

function load(): Saved {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem("settings") ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

const emptyCounts = () => ({ normal: 0, suspicious: 0, threat: 0 });
const emptyStats = () => ({ packets: 0, bytes: 0, dropped: 0, openFlows: 0, inferUs: 0, total: 0, agree: 0, withTruth: 0 });

class Store {
  view = $state<View>("home");
  mode = $state<Mode>("idle");
  scenario = $state("tour");
  progress = $state(0);
  /** Демо дограло до кінця, результати ще на екрані. */
  finished = $state(false);
  busy = $state(false);
  error = $state.raw<UiError | null>(null);
  toast = $state<string | null>(null);

  settings = $state<Saved>(load());
  network = $state.raw<Network | null>(null);
  networkError = $state.raw<UiError | null>(null);
  model = $state.raw<ModelInfo | null>(null);

  flows = $state.raw<Flow[]>([]);
  /** Остання порція – для анімації. */
  fresh = $state.raw<Flow[]>([]);
  incidents = $state.raw<Incident[]>([]);
  history = $state.raw<Second[]>([]);
  counts = $state(emptyCounts());
  classCounts = $state.raw<number[]>(CLASSES.map(() => 0));
  stats = $state(emptyStats());
  startedAt = $state(0);
  now = $state(Date.now());
  selected = $state.raw<Flow | null>(null);

  readonly current = $derived(this.mode === "idle" ? [] : this.incidents.filter((i) => this.now - i.last < DANGER_MS));
  readonly status = $derived<"idle" | "safe" | "warn" | "danger">(
    this.mode === "idle" ? (this.finished ? "safe" : "idle")
      : this.current.length ? "danger"
        : this.history.slice(-10).some((s) => s.suspicious || s.threat) ? "warn" : "safe",
  );

  #session = 0;
  #byKey = new Map<string, Incident>();

  async init() {
    await listen<Tick>("tick", (e) => this.#onTick(e.payload));
    await listen<Ended>("ended", (e) => this.#onEnded(e.payload));
    setInterval(() => (this.now = Date.now()), 1000);
    this.model = await invoke<ModelInfo>("model_info");
    await this.refreshNetwork();
  }

  verdictOf(f: Flow): Verdict {
    return verdict(f, this.settings.sensitivity);
  }

  save(patch: Partial<Saved>) {
    Object.assign(this.settings, patch);
    localStorage.setItem("settings", JSON.stringify(this.settings));
  }

  async refreshNetwork() {
    try {
      this.network = await invoke<Network>("network");
      this.networkError = null;
    } catch (e) {
      this.network = null;
      this.networkError = e as UiError;
    }
  }

  get device() {
    const all = this.network?.interfaces ?? [];
    return all.find((i) => i.name === this.settings.device) ?? all.find((i) => i.name === this.network?.defaultName) ?? null;
  }

  async startLive() {
    await this.refreshNetwork();
    const device = this.device;
    if (!device) {
      this.error = this.networkError ?? { code: "no_interface", detail: "" };
      return;
    }
    await this.#start("live", () => invoke<number>("start_live", { device: device.name }));
  }

  async startDemo(scenario: string) {
    this.scenario = scenario;
    await this.#start("demo", () => invoke<number>("start_demo", { scenario }));
  }

  async grantAccess() {
    try {
      await invoke("grant_capture_access");
      await this.startLive();
    } catch (e) {
      this.error = e as UiError;
    }
  }

  async stop() {
    this.#session = 0;
    this.mode = "idle";
    this.finished = this.stats.total > 0;
    await invoke("stop");
  }

  features(id: number) {
    return invoke<number[] | null>("flow_features", { id });
  }

  async exportCsv() {
    const head = ["Тип", "Звідки", "Куди", "З'єднань", "Різних портів", "Імовірність, %", "Початок", "Останнє"];
    const iso = (t: number) => new Date(t).toISOString();
    const rows = this.incidents.map((i) => [
      CLASSES[i.class].name, i.src, i.dst, i.count, i.ports.size, Math.round(i.maxP * 100), iso(i.first), iso(i.last),
    ]);
    const content = "\ufeff" + [head, ...rows].map((r) => r.map(csvCell).join(";")).join("\r\n");
    const name = `NetVarta_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.csv`;
    try {
      this.notify(`Збережено: ${await invoke<string>("save_report", { name, content })}`);
    } catch (e) {
      this.notify(`Не вдалося зберегти: ${(e as UiError).detail}`);
    }
  }

  notify(text: string) {
    this.toast = text;
    setTimeout(() => { if (this.toast === text) this.toast = null; }, 5000);
  }

  async #start(mode: Mode, run: () => Promise<number>) {
    if (this.busy) return;
    this.busy = true;
    this.error = null;
    try {
      const session = await run();
      this.#reset();
      this.#session = session;
      this.mode = mode;
      this.startedAt = Date.now();
      this.view = "home";
    } catch (e) {
      this.error = e as UiError;
    } finally {
      this.busy = false;
    }
  }

  #reset() {
    this.#byKey = new Map();
    this.flows = [];
    this.fresh = [];
    this.incidents = [];
    this.history = [];
    this.counts = emptyCounts();
    this.classCounts = CLASSES.map(() => 0);
    this.stats = emptyStats();
    this.progress = 0;
    this.finished = false;
    this.selected = null;
  }

  #onTick(t: Tick) {
    if (t.session !== this.#session) return;
    this.now = Date.now();
    const batch = emptyCounts();
    const classCounts = this.classCounts.slice();
    for (const f of t.flows) {
      const v = this.verdictOf(f);
      batch[v]++;
      classCounts[f.class]++;
      if (v === "threat") addThreat(this.#byKey, f);
      if (f.truth !== null) {
        this.stats.withTruth++;
        if (f.truth === f.class) this.stats.agree++;
      }
    }
    for (const s of t.scans) addScan(this.#byKey, s);
    if (t.flows.length) {
      this.classCounts = classCounts;
      this.flows = [...t.flows.slice().reverse(), ...this.flows].slice(0, MAX_FLOWS);
      this.fresh = t.flows;
    }
    if (batch.threat || t.scans.length) this.#publishIncidents();
    for (const k of ["normal", "suspicious", "threat"] as const) this.counts[k] += batch[k];
    this.history = pushHistory(this.history, this.now, batch);
    Object.assign(this.stats, {
      packets: t.packets, bytes: t.bytes, dropped: t.dropped, openFlows: t.openFlows, total: this.stats.total + t.flows.length,
    });
    if (t.inferUs) this.stats.inferUs = t.inferUs;
    this.progress = t.progress ?? 0;
  }

  #onEnded(e: Ended) {
    if (e.session !== this.#session) return;
    this.#session = 0;
    this.mode = "idle";
    this.finished = true;
    if (e.error) this.error = { code: "capture_lost", detail: e.error };
  }

  #publishIncidents() {
    this.incidents = [...this.#byKey.values()].filter(isConfirmed).map((i) => ({ ...i })).sort((a, b) => b.last - a.last);
  }
}

export const store = new Store();
