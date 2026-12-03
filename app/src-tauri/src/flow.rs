//! Збирання пакетів у двонапрямлені з'єднання та обчислення 69 ознак.
//!
//! Модель навчена на CSV, створених CICFlowMeter 2017 року, тому тут навмисно відтворено і його особливості
//! (їх видно з самих даних CIC-IDS2017): перший пакет двічі входить у статистику довжин; прапорці беруться лише з
//! першого пакета і лежать у переставлених стовпцях; UDP-пакет отримує довжину заголовка останнього TCP-пакета;
//! з'єднання завершує перший FIN. Без цього живий трафік не відповідав би навчальному розподілу.

use crate::model::{Features, N_FEATURES};
use crate::packet::{flag, Packet, TCP};
use std::collections::HashMap;
use std::net::IpAddr;

const FLOW_TIMEOUT_US: i64 = 120_000_000;
const ACTIVITY_TIMEOUT_US: i64 = 5_000_000;
/// CICFlowMeter чекав би 120 с; наживо з'єднання без нових пакетів віддаємо раніше, щоб не затримувати тривогу.
const IDLE_FLUSH_US: i64 = 15_000_000;
const MAX_FLOWS: usize = 100_000;

/// Потокова статистика (алгоритм Велфорда), вибіркове відхилення як в Apache Commons Math.
#[derive(Clone, Copy)]
struct Stat {
    n: f64,
    mean: f64,
    m2: f64,
    sum: f64,
    min: f64,
    max: f64,
}

impl Stat {
    const EMPTY: Stat = Stat { n: 0.0, mean: 0.0, m2: 0.0, sum: 0.0, min: 0.0, max: 0.0 };

    fn add(&mut self, v: f64) {
        self.min = if self.n == 0.0 { v } else { self.min.min(v) };
        self.max = if self.n == 0.0 { v } else { self.max.max(v) };
        self.n += 1.0;
        self.sum += v;
        let d = v - self.mean;
        self.mean += d / self.n;
        self.m2 += d * (v - self.mean);
    }
    fn variance(&self) -> f64 {
        if self.n > 1.0 { self.m2 / (self.n - 1.0) } else { 0.0 }
    }
    fn std(&self) -> f64 {
        self.variance().sqrt()
    }
}

/// Один напрямок з'єднання.
#[derive(Clone, Copy)]
struct Half {
    len: Stat,
    iat: Stat,
    last_us: i64,
    header_bytes: f64,
    window: f64,
}

impl Half {
    const EMPTY: Half = Half { len: Stat::EMPTY, iat: Stat::EMPTY, last_us: 0, header_bytes: 0.0, window: -1.0 };

    fn add(&mut self, p: &Packet, header: f64) {
        if self.len.n > 0.0 {
            self.iat.add((p.ts_us - self.last_us) as f64);
        }
        self.last_us = p.ts_us;
        self.len.add(p.payload as f64);
        self.header_bytes += header;
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct Key {
    a: (IpAddr, u16),
    b: (IpAddr, u16),
    protocol: u8,
}

impl Key {
    fn of(p: &Packet) -> Self {
        let (x, y) = ((p.src, p.src_port), (p.dst, p.dst_port));
        let (a, b) = if x <= y { (x, y) } else { (y, x) };
        Key { a, b, protocol: p.protocol }
    }
}

struct Flow {
    first: Packet,
    start_us: i64,
    last_us: i64,
    fwd: Half,
    bwd: Half,
    all_len: Stat,
    iat: Stat,
    act_data_fwd: f64,
    min_seg_fwd: f64,
    active: Stat,
    idle: Stat,
    active_start: i64,
    active_end: i64,
}

/// Завершене з'єднання, готове до класифікації.
#[derive(Clone, Debug)]
pub struct FlowRecord {
    pub src: IpAddr,
    pub dst: IpAddr,
    pub src_port: u16,
    pub dst_port: u16,
    pub protocol: u8,
    pub features: Features,
}

impl Flow {
    fn new(p: &Packet, header: f64) -> Self {
        let mut f = Flow {
            first: *p,
            start_us: p.ts_us,
            last_us: p.ts_us,
            fwd: Half::EMPTY,
            bwd: Half::EMPTY,
            all_len: Stat::EMPTY,
            iat: Stat::EMPTY,
            act_data_fwd: 0.0,
            min_seg_fwd: header,
            active: Stat::EMPTY,
            idle: Stat::EMPTY,
            active_start: p.ts_us,
            active_end: p.ts_us,
        };
        f.all_len.add(p.payload as f64); // перший пакет враховується двічі – особливість CICFlowMeter 2017
        f.all_len.add(p.payload as f64);
        f.fwd.add(p, header);
        if p.protocol == TCP {
            f.fwd.window = p.window as f64;
        }
        f
    }

    fn add(&mut self, p: &Packet, header: f64) {
        self.update_activity(p.ts_us);
        self.all_len.add(p.payload as f64);
        if p.src == self.first.src && p.src_port == self.first.src_port {
            self.fwd.add(p, header);
            self.min_seg_fwd = self.min_seg_fwd.min(header);
            if p.payload > 0 {
                self.act_data_fwd += 1.0;
            }
        } else {
            self.bwd.add(p, header);
            if p.protocol == TCP {
                self.bwd.window = p.window as f64;
            }
        }
        self.iat.add((p.ts_us - self.last_us) as f64);
        self.last_us = p.ts_us;
    }

    fn update_activity(&mut self, now: i64) {
        if now - self.active_end > ACTIVITY_TIMEOUT_US {
            if self.active_end > self.active_start {
                self.active.add((self.active_end - self.active_start) as f64);
            }
            self.idle.add((now - self.active_end) as f64);
            self.active_start = now;
        }
        self.active_end = now;
    }

    /// None для з'єднань нульової тривалості: у навчальних даних такі рядки (Inf/NaN) вилучено.
    fn finish(&self) -> Option<FlowRecord> {
        let dur = (self.last_us - self.start_us) as f64;
        if dur <= 0.0 {
            return None;
        }
        let sec = dur / 1e6;
        let (f, b, l) = (&self.fwd, &self.bwd, &self.all_len);
        let n = f.len.n + b.len.n;
        let has = |bit: u8| (self.first.flags & bit != 0) as u8 as f64;
        let ecn = has(flag::ECE | flag::CWR);
        let features: Features = [
            dur,
            f.len.n,
            b.len.n,
            f.len.sum,
            b.len.sum,
            f.len.max,
            f.len.min,
            f.len.mean,
            f.len.std(),
            b.len.max,
            b.len.min,
            b.len.mean,
            b.len.std(),
            (f.len.sum + b.len.sum) / sec,
            n / sec,
            self.iat.mean,
            self.iat.std(),
            self.iat.max,
            self.iat.min,
            f.iat.sum,
            f.iat.mean,
            f.iat.std(),
            f.iat.max,
            f.iat.min,
            b.iat.sum,
            b.iat.mean,
            b.iat.std(),
            b.iat.max,
            b.iat.min,
            has(flag::PSH), // fwd_psh_flags
            has(flag::URG), // fwd_urg_flags
            f.header_bytes,
            b.header_bytes,
            f.len.n / sec,
            b.len.n / sec,
            l.min,
            l.max,
            l.mean,
            l.std(),
            l.variance(),
            has(flag::RST), // стовпець «fin_flag_count»
            has(flag::PSH), // «syn_flag_count»
            ecn,            // «rst_flag_count»
            has(flag::SYN), // «psh_flag_count»
            has(flag::ACK), // «ack_flag_count»
            has(flag::FIN), // «urg_flag_count»
            has(flag::URG), // «cwe_flag_count»
            ecn,            // «ece_flag_count»
            (b.len.n / f.len.n).floor(),
            l.sum / n,
            f.len.mean,
            b.len.mean,
            f.header_bytes,
            f.len.n,
            f.len.sum,
            b.len.n,
            b.len.sum,
            f.window,
            b.window,
            self.act_data_fwd,
            self.min_seg_fwd,
            self.active.mean,
            self.active.std(),
            self.active.max,
            self.active.min,
            self.idle.mean,
            self.idle.std(),
            self.idle.max,
            self.idle.min,
        ];
        debug_assert_eq!(features.len(), N_FEATURES);
        let p = &self.first;
        Some(FlowRecord { src: p.src, dst: p.dst, src_port: p.src_port, dst_port: p.dst_port, protocol: p.protocol, features })
    }
}

pub struct FlowTable {
    flows: HashMap<Key, Flow>,
    last_tcp_header: u32,
}

impl FlowTable {
    pub fn new() -> Self {
        FlowTable { flows: HashMap::new(), last_tcp_header: 20 }
    }

    pub fn len(&self) -> usize {
        self.flows.len()
    }

    /// Додає пакет; повертає з'єднання, якщо воно завершилось.
    pub fn add(&mut self, p: &Packet) -> Option<FlowRecord> {
        if let Some(h) = p.tcp_header {
            self.last_tcp_header = h;
        }
        let header = self.last_tcp_header as f64;
        let key = Key::of(p);
        let Some(flow) = self.flows.get_mut(&key) else {
            if self.flows.len() < MAX_FLOWS {
                self.flows.insert(key, Flow::new(p, header));
            }
            return None;
        };
        if p.ts_us - flow.start_us > FLOW_TIMEOUT_US {
            return self.flows.insert(key, Flow::new(p, header))?.finish();
        }
        flow.add(p, header);
        if p.flags & flag::FIN != 0 {
            return self.flows.remove(&key)?.finish();
        }
        None
    }

    /// Віддає з'єднання, що замовкли або тривають довше тайм-ауту.
    pub fn flush_idle(&mut self, now_us: i64) -> Vec<FlowRecord> {
        let mut done = Vec::new();
        self.flows.retain(|_, f| {
            let expired = now_us - f.last_us > IDLE_FLUSH_US || now_us - f.start_us > FLOW_TIMEOUT_US;
            if expired {
                done.extend(f.finish());
            }
            !expired
        });
        done
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pkt(ts: i64, fwd: bool, payload: u32, hdr: Option<u32>, flags: u8, window: u16) -> Packet {
        let (c, s) = (("172.16.0.1".parse().unwrap(), 46031), ("192.168.10.50".parse().unwrap(), 21));
        let (a, b) = if fwd { (c, s) } else { (s, c) };
        Packet {
            ts_us: ts, src: a.0, dst: b.0, src_port: a.1, dst_port: b.1,
            protocol: if hdr.is_some() { 6 } else { 17 }, payload, tcp_header: hdr, flags, window,
        }
    }

    fn feature(r: &FlowRecord, name: &str) -> f64 {
        let info: serde_json::Value = serde_json::from_str(include_str!("../assets/model_info.json")).unwrap();
        let i = info["features"].as_array().unwrap().iter().position(|f| f == name).unwrap();
        r.features[i]
    }

    /// Реальний рядок PortScan (порт 21) з CIC-IDS2017: SYN → SYN,ACK → RST.
    #[test]
    fn reproduces_dataset_portscan_row() {
        let mut t = FlowTable::new();
        t.add(&pkt(0, true, 2, Some(24), flag::SYN, 1024));
        t.add(&pkt(123, false, 2, Some(24), flag::SYN | flag::ACK, 29200));
        t.add(&pkt(871, true, 6, Some(20), flag::RST, 0));
        let r = t.flush_idle(20_000_000).remove(0);
        for (name, want) in [
            ("flow_duration", 871.0), ("total_fwd_packets", 2.0), ("total_backward_packets", 1.0),
            ("fwd_packet_length_mean", 4.0), ("fwd_packet_length_std", 2.828427125), ("flow_bytes_s", 11481.05626),
            ("flow_iat_mean", 435.5), ("flow_iat_std", 441.9417382), ("fwd_iat_total", 871.0),
            ("fwd_header_length40", 44.0), ("bwd_header_length", 24.0), ("packet_length_mean", 3.0),
            ("packet_length_std", 2.0), ("psh_flag_count", 1.0), ("ack_flag_count", 0.0), ("syn_flag_count", 0.0),
            ("down_up_ratio", 0.0), ("average_packet_size", 4.0), ("init_win_bytes_forward", 1024.0),
            ("init_win_bytes_backward", 29200.0), ("act_data_pkt_fwd", 1.0), ("min_seg_size_forward", 20.0),
        ] {
            assert!((feature(&r, name) - want).abs() < 1e-4, "{name}: {} != {want}", feature(&r, name));
        }
    }

    /// Наскрізно: сирі пакети двох типових сканувань (SYN → RST) → ознаки → модель.
    #[test]
    fn port_scan_packets_are_recognised_by_the_model() {
        let forest = crate::model::Forest::embedded();
        for (payload, header, window) in [(2, 24, 1024), (0, 40, 29200)] {
            let mut t = FlowTable::new();
            t.add(&pkt(0, true, payload, Some(header), flag::SYN, window));
            t.add(&pkt(60, false, 6, Some(20), flag::RST | flag::ACK, 0));
            let r = t.flush_idle(20_000_000).remove(0);
            let class = crate::model::argmax(&forest.predict(&r.features));
            assert_eq!(crate::model::CLASSES[class], "PortScan", "header {header}");
        }
    }

    /// Реальний рядок DNS (UDP) з CIC-IDS2017: довжини 36/36/68/68, заголовок «успадкований» від TCP (32).
    #[test]
    fn reproduces_dataset_dns_row() {
        let mut t = FlowTable::new();
        let mut other = pkt(0, true, 0, Some(32), flag::ACK, 1);
        other.src_port = 1;
        t.add(&other);
        t.add(&pkt(0, true, 36, None, 0, 0));
        t.add(&pkt(3, true, 36, None, 0, 0));
        t.add(&pkt(169, false, 68, None, 0, 0));
        t.add(&pkt(173, false, 68, None, 0, 0));
        let r = t.flush_idle(20_000_000).into_iter().find(|r| r.protocol == 17).unwrap();
        for (name, want) in [
            ("flow_iat_mean", 57.66666667), ("flow_iat_std", 93.82075108), ("packet_length_mean", 48.8),
            ("packet_length_variance", 307.2), ("average_packet_size", 61.0), ("fwd_header_length40", 64.0),
            ("init_win_bytes_forward", -1.0), ("down_up_ratio", 1.0), ("min_seg_size_forward", 32.0),
        ] {
            assert!((feature(&r, name) - want).abs() < 1e-4, "{name}: {} != {want}", feature(&r, name));
        }
    }

    #[test]
    fn activity_gap_gives_active_and_idle() {
        let mut t = FlowTable::new();
        for ts in [0, 1000, 8_001_000, 8_002_000] {
            t.add(&pkt(ts, true, 10, Some(20), flag::ACK, 5));
        }
        let r = t.flush_idle(60_000_000).remove(0);
        assert_eq!((feature(&r, "active_mean"), feature(&r, "idle_mean")), (1000.0, 8_000_000.0));
    }

    #[test]
    fn fin_closes_flow_and_single_packet_flow_is_dropped() {
        let mut t = FlowTable::new();
        t.add(&pkt(0, true, 0, Some(20), flag::SYN, 5));
        assert!(t.add(&pkt(10, false, 0, Some(20), flag::FIN, 5)).is_some());
        t.add(&pkt(20, true, 0, Some(20), flag::ACK, 5));
        assert!(t.flush_idle(60_000_000).is_empty());
        assert_eq!(t.len(), 0);
    }
}
