//! Демо-режим: відтворення відкладених (тестових) з'єднань CIC-IDS2017, яких модель не бачила під час навчання.

use crate::model::{Features, Reader, CLASSES, N_CLASSES};
use std::net::{IpAddr, Ipv4Addr};
use std::time::Duration;

#[derive(Clone)]
pub struct DemoFlow {
    pub src: IpAddr,
    pub dst: IpAddr,
    pub src_port: u16,
    pub dst_port: u16,
    pub protocol: u8,
    /// Справжній клас із датасету – лише для показу помилок моделі, у класифікації не бере участі.
    pub label: usize,
    pub features: Features,
}

pub fn parse_flows(bytes: &[u8]) -> Vec<DemoFlow> {
    let mut r = Reader(bytes);
    let n = r.u32();
    (0..n)
        .map(|_| DemoFlow {
            src: Ipv4Addr::from(r.take::<4>()).into(),
            dst: Ipv4Addr::from(r.take::<4>()).into(),
            src_port: r.u16(),
            dst_port: r.u16(),
            protocol: r.u8(),
            label: r.u8() as usize,
            features: std::array::from_fn(|_| r.f64()),
        })
        .collect()
}

pub fn embedded_flows() -> Vec<DemoFlow> {
    parse_flows(include_bytes!("../assets/demo.bin"))
}

const CALM: Duration = Duration::from_secs(5);
const ATTACK: Duration = Duration::from_secs(12);
const BENIGN_PER_SEC: f64 = 12.0;

/// Фази сценарію: (клас атаки або None для звичайного трафіку, тривалість). Порядок класів – `CLASSES`.
fn phases(scenario: usize) -> Vec<(usize, Duration)> {
    match scenario {
        0 => vec![(0, Duration::from_secs(20))],
        c if c < N_CLASSES => vec![(0, CALM), (c, ATTACK), (0, CALM)],
        _ => std::iter::once((0, CALM)).chain((1..N_CLASSES).flat_map(|c| [(c, ATTACK), (0, CALM)])).collect(),
    }
}

/// Номер сценарію «усі атаки по черзі».
pub const TOUR: usize = N_CLASSES;

pub fn scenario_index(id: &str) -> Option<usize> {
    if id == "tour" { Some(TOUR) } else { CLASSES.iter().position(|c| *c == id) }
}

pub struct Scenario {
    schedule: Vec<(Duration, usize)>, // момент відправлення, індекс у flows
    next: usize,
    total: Duration,
}

impl Scenario {
    pub fn new(scenario: usize, flows: &[DemoFlow]) -> Self {
        let of = |c: usize| (0..flows.len()).filter(move |&i| flows[i].label == c).collect::<Vec<_>>();
        let benign = of(0);
        let mut schedule = Vec::new();
        let (mut start, mut benign_at) = (Duration::ZERO, 0usize);
        for (class, length) in phases(scenario) {
            let n = (length.as_secs_f64() * BENIGN_PER_SEC) as usize;
            for k in 0..n {
                schedule.push((start + length.mul_f64(k as f64 / n as f64), benign[benign_at % benign.len()]));
                benign_at += 1;
            }
            if class != 0 {
                let attack = of(class);
                for (k, &i) in attack.iter().enumerate() {
                    schedule.push((start + length.mul_f64(k as f64 / attack.len() as f64), i));
                }
            }
            start += length;
        }
        schedule.sort_by_key(|s| s.0);
        Scenario { schedule, next: 0, total: start }
    }

    /// Індекси з'єднань, чий час настав.
    pub fn due(&mut self, elapsed: Duration) -> Vec<usize> {
        let from = self.next;
        while self.next < self.schedule.len() && self.schedule[self.next].0 <= elapsed {
            self.next += 1;
        }
        self.schedule[from..self.next].iter().map(|s| s.1).collect()
    }

    pub fn progress(&self, elapsed: Duration) -> f64 {
        (elapsed.as_secs_f64() / self.total.as_secs_f64()).min(1.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_scenario_plays_every_flow_once_and_finishes() {
        let flows = embedded_flows();
        for s in 0..=TOUR {
            let mut sc = Scenario::new(s, &flows);
            let total = sc.schedule.len();
            let first = sc.due(Duration::from_secs(1)).len();
            let rest = sc.due(Duration::from_secs(10_000)).len();
            assert_eq!(first + rest, total);
            assert!(first > 0 && sc.due(Duration::from_secs(20_000)).is_empty());
        }
    }
}
