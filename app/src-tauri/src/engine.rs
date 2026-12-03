//! Сеанс спостереження: джерело (демо або мережа) → модель → події для інтерфейсу.

use crate::demo::{self, DemoFlow, Scenario};
use crate::flow::{FlowRecord, FlowTable};
use crate::model::{argmax, Features, Forest, Probabilities};
use crate::pcap::{Capture, Next};
use serde::Serialize;
use std::collections::{HashMap, HashSet, VecDeque};
use std::net::IpAddr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::{AppHandle, Emitter};

const TICK: Duration = Duration::from_millis(250);
const KEPT_FEATURES: usize = 5000;
const SCAN_WINDOW: Duration = Duration::from_secs(60);
/// Поріг правила сканування – той самий, що в notebooks/04_graph_anomaly.
const SCAN_PORTS: usize = 100;

#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
struct FlowView {
    id: u64,
    ts: u64,
    src: IpAddr,
    dst: IpAddr,
    src_port: u16,
    dst_port: u16,
    protocol: u8,
    packets: f64,
    bytes: f64,
    duration_ms: f64,
    class: usize,
    probs: Probabilities,
    truth: Option<usize>,
}

#[derive(Serialize, Clone)]
struct ScanAlert {
    src: IpAddr,
    dst: IpAddr,
    ports: usize,
    ts: u64,
}

#[derive(Serialize, Clone)]
#[serde(rename_all = "camelCase")]
struct Tick {
    session: u64,
    flows: Vec<FlowView>,
    scans: Vec<ScanAlert>,
    packets: u64,
    bytes: u64,
    dropped: u32,
    open_flows: usize,
    infer_us: f64,
    progress: Option<f64>,
}

#[derive(Serialize, Clone)]
struct Ended {
    session: u64,
    error: Option<String>,
}

pub enum Source {
    Demo(usize),
    Live(Capture),
}

/// Правило «≥ SCAN_PORTS різних портів однієї цілі за хвилину від одного IP».
#[derive(Default)]
struct ScanRule {
    seen: HashMap<(IpAddr, IpAddr), (Instant, HashSet<u16>)>,
}

impl ScanRule {
    fn check(&mut self, src: IpAddr, dst: IpAddr, src_port: u16, dst_port: u16, now: Instant) -> Option<usize> {
        // відповіді серверів, чиє з'єднання почалося до запуску: порт джерела службовий
        if src_port < 1024 {
            return None;
        }
        let (start, ports) = self.seen.entry((src, dst)).or_insert_with(|| (now, HashSet::new()));
        if now - *start > SCAN_WINDOW {
            (*start, *ports) = (now, HashSet::new());
        }
        (ports.insert(dst_port) && ports.len() == SCAN_PORTS).then_some(SCAN_PORTS)
    }

    fn prune(&mut self, now: Instant) {
        self.seen.retain(|_, (start, _)| now - *start <= SCAN_WINDOW);
    }
}

struct Running {
    stop: Arc<AtomicBool>,
    thread: JoinHandle<()>,
}

pub struct Engine {
    forest: Arc<Forest>,
    demo_flows: Arc<Vec<DemoFlow>>,
    features: Arc<Mutex<VecDeque<(u64, Features)>>>,
    running: Mutex<(u64, Option<Running>)>,
}

impl Engine {
    pub fn new() -> Self {
        Engine {
            forest: Arc::new(Forest::embedded()),
            demo_flows: Arc::new(demo::embedded_flows()),
            features: Arc::default(),
            running: Mutex::new((0, None)),
        }
    }

    /// Запускає новий сеанс (попередній зупиняється) і повертає його номер.
    pub fn start(&self, app: AppHandle, source: Source) -> u64 {
        let mut running = self.running.lock().unwrap();
        halt(running.1.take());
        running.0 += 1;
        let session = running.0;
        self.features.lock().unwrap().clear();
        let stop = Arc::new(AtomicBool::new(false));
        let mut worker = Worker {
            app,
            session,
            stop: stop.clone(),
            forest: self.forest.clone(),
            features: self.features.clone(),
            scan: ScanRule::default(),
            next_id: 0,
            pending: Vec::new(),
            scans: Vec::new(),
            infer: (Duration::ZERO, 0),
            totals: Totals::default(),
        };
        let demo_flows = self.demo_flows.clone();
        let thread = thread::spawn(move || {
            let error = match source {
                Source::Demo(s) => worker.run_demo(Scenario::new(s, &demo_flows), &demo_flows),
                Source::Live(capture) => worker.run_live(capture),
            };
            let _ = worker.app.emit("ended", Ended { session, error });
        });
        running.1 = Some(Running { stop, thread });
        session
    }

    pub fn stop(&self) {
        halt(self.running.lock().unwrap().1.take());
    }

    pub fn features(&self, id: u64) -> Option<Vec<f64>> {
        let kept = self.features.lock().unwrap();
        kept.iter().find(|f| f.0 == id).map(|f| f.1.to_vec())
    }
}

fn halt(running: Option<Running>) {
    if let Some(r) = running {
        r.stop.store(true, Ordering::Relaxed);
        let _ = r.thread.join();
    }
}

#[derive(Default)]
struct Totals {
    packets: u64,
    bytes: u64,
    dropped: u32,
}

struct Worker {
    app: AppHandle,
    session: u64,
    stop: Arc<AtomicBool>,
    forest: Arc<Forest>,
    features: Arc<Mutex<VecDeque<(u64, Features)>>>,
    scan: ScanRule,
    next_id: u64,
    pending: Vec<FlowView>,
    scans: Vec<ScanAlert>,
    infer: (Duration, u32),
    totals: Totals,
}

impl Worker {
    fn stopped(&self) -> bool {
        self.stop.load(Ordering::Relaxed)
    }

    fn run_demo(&mut self, mut scenario: Scenario, flows: &[DemoFlow]) -> Option<String> {
        let start = Instant::now();
        while !self.stopped() {
            let elapsed = start.elapsed();
            for i in scenario.due(elapsed) {
                let f = &flows[i];
                let packets = f.features[1] + f.features[2];
                let bytes = f.features[3] + f.features[4];
                self.totals.packets += packets as u64;
                self.totals.bytes += bytes as u64;
                let record = FlowRecord {
                    src: f.src, dst: f.dst, src_port: f.src_port, dst_port: f.dst_port,
                    protocol: f.protocol, features: f.features,
                };
                self.classify(record, Some(f.label));
            }
            let progress = scenario.progress(elapsed);
            self.emit_tick(0, Some(progress));
            if progress >= 1.0 {
                break;
            }
            thread::sleep(TICK);
        }
        None
    }

    fn run_live(&mut self, mut capture: Capture) -> Option<String> {
        let mut table = FlowTable::new();
        let mut last_tick = Instant::now();
        while !self.stopped() {
            match capture.next() {
                Next::Packet { packet, bytes } => {
                    self.totals.packets += 1;
                    self.totals.bytes += bytes as u64;
                    if let Some(flow) = packet.and_then(|p| table.add(&p)) {
                        self.classify(flow, None);
                    }
                }
                Next::Timeout => {}
                Next::Closed(reason) => return Some(reason),
            }
            if last_tick.elapsed() >= TICK {
                last_tick = Instant::now();
                for flow in table.flush_idle(now_ms() as i64 * 1000) {
                    self.classify(flow, None);
                }
                self.scan.prune(last_tick);
                self.totals.dropped = capture.dropped();
                self.emit_tick(table.len(), None);
            }
        }
        None
    }

    fn classify(&mut self, f: FlowRecord, truth: Option<usize>) {
        let started = Instant::now();
        let probs = self.forest.predict(&f.features);
        self.infer.0 += started.elapsed();
        self.infer.1 += 1;
        self.next_id += 1;
        let (id, ts) = (self.next_id, now_ms());
        if let Some(ports) = self.scan.check(f.src, f.dst, f.src_port, f.dst_port, started) {
            self.scans.push(ScanAlert { src: f.src, dst: f.dst, ports, ts });
        }
        {
            let mut kept = self.features.lock().unwrap();
            if kept.len() == KEPT_FEATURES {
                kept.pop_front();
            }
            kept.push_back((id, f.features));
        }
        self.pending.push(FlowView {
            id, ts, src: f.src, dst: f.dst, src_port: f.src_port, dst_port: f.dst_port, protocol: f.protocol,
            packets: f.features[1] + f.features[2],
            bytes: f.features[3] + f.features[4],
            duration_ms: f.features[0] / 1000.0,
            class: argmax(&probs),
            probs, truth,
        });
    }

    fn emit_tick(&mut self, open_flows: usize, progress: Option<f64>) {
        let (time, n) = std::mem::take(&mut self.infer);
        let tick = Tick {
            session: self.session,
            flows: std::mem::take(&mut self.pending),
            scans: std::mem::take(&mut self.scans),
            packets: self.totals.packets,
            bytes: self.totals.bytes,
            dropped: self.totals.dropped,
            open_flows,
            infer_us: if n > 0 { time.as_secs_f64() * 1e6 / n as f64 } else { 0.0 },
            progress,
        };
        let _ = self.app.emit("tick", tick);
    }
}

fn now_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_millis() as u64
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scan_rule_fires_once_and_ignores_server_replies() {
        let (a, b): (IpAddr, IpAddr) = ("10.0.0.1".parse().unwrap(), "10.0.0.2".parse().unwrap());
        let now = Instant::now();
        let mut rule = ScanRule::default();
        assert_eq!((1..=300).filter(|&p| rule.check(a, b, 40000, p, now).is_some()).count(), 1);
        let mut rule = ScanRule::default();
        assert!((1..=300).all(|p| rule.check(a, b, 443, 50000 + p, now).is_none()));
    }
}
