export interface Flow {
  id: number; ts: number; src: string; dst: string; srcPort: number; dstPort: number; protocol: number;
  packets: number; bytes: number; durationMs: number; class: number; probs: number[]; truth: number | null;
}
export interface ScanAlert { src: string; dst: string; ports: number; ts: number }
export interface Tick {
  session: number; flows: Flow[]; scans: ScanAlert[]; packets: number; bytes: number; dropped: number;
  openFlows: number; inferUs: number; progress: number | null;
}
export interface Ended { session: number; error: string | null }
export interface NetInterface { name: string; title: string; addresses: string[] }
export interface Network { interfaces: NetInterface[]; defaultName: string | null }
export interface UiError { code: string; detail: string }
export interface ModelInfo {
  features: string[]; classes: string[]; nodes: number; trees: number; n_train: number; n_test: number;
  accuracy: number; macro_f1: number; attack_recall: number; fpr: number;
  precision: number[]; recall: number[]; f1: number[]; confusion: number[][]; importance: [string, number][];
}
