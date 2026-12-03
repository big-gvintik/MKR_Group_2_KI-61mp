//! Random Forest, навчений у Spark ML (notebooks/02_train) і експортований `tools/export_assets.py`.

pub const N_FEATURES: usize = 69;
pub const N_CLASSES: usize = 8;
pub const CLASSES: [&str; N_CLASSES] =
    ["BENIGN", "DoS", "DDoS", "PortScan", "BruteForce", "WebAttack", "Bot", "Other"];

pub type Features = [f64; N_FEATURES];
pub type Probabilities = [f64; N_CLASSES];

enum Node {
    Leaf(Probabilities),
    Split { feature: usize, threshold: f64, left: usize, right: usize },
}

pub struct Forest {
    trees: Vec<Vec<Node>>,
}

/// Послідовне читання little-endian буфера; паніка на пошкодженому вбудованому ресурсі навмисна (fail fast).
pub struct Reader<'a>(pub &'a [u8]);

impl Reader<'_> {
    pub fn take<const N: usize>(&mut self) -> [u8; N] {
        let (head, tail) = self.0.split_at(N);
        self.0 = tail;
        head.try_into().unwrap()
    }
    pub fn u8(&mut self) -> u8 {
        self.take::<1>()[0]
    }
    pub fn u16(&mut self) -> u16 {
        u16::from_le_bytes(self.take())
    }
    pub fn u32(&mut self) -> u32 {
        u32::from_le_bytes(self.take())
    }
    pub fn f32(&mut self) -> f32 {
        f32::from_le_bytes(self.take())
    }
    pub fn f64(&mut self) -> f64 {
        f64::from_le_bytes(self.take())
    }
}

impl Forest {
    pub fn embedded() -> Self {
        Self::parse(include_bytes!("../assets/model.bin"))
    }

    fn parse(bytes: &[u8]) -> Self {
        let mut r = Reader(bytes);
        assert_eq!(&r.take::<4>(), b"NVRF", "пошкоджений файл моделі");
        assert_eq!(r.u32() as usize, N_FEATURES);
        assert_eq!(r.u32() as usize, N_CLASSES);
        let n_trees = r.u32();
        let trees = (0..n_trees)
            .map(|_| {
                let n = r.u32();
                (0..n)
                    .map(|_| match r.u8() {
                        0 => Node::Leaf(std::array::from_fn(|_| r.f32() as f64)),
                        _ => Node::Split {
                            feature: r.u16() as usize,
                            threshold: r.f64(),
                            left: r.u32() as usize,
                            right: r.u32() as usize,
                        },
                    })
                    .collect()
            })
            .collect();
        Forest { trees }
    }

    /// Як у Spark: середнє розподілів листків усіх дерев.
    pub fn predict(&self, x: &Features) -> Probabilities {
        let mut sum = [0.0; N_CLASSES];
        for tree in &self.trees {
            let mut i = 0;
            let leaf = loop {
                match &tree[i] {
                    Node::Leaf(p) => break p,
                    Node::Split { feature, threshold, left, right } => {
                        i = if x[*feature] <= *threshold { *left } else { *right }
                    }
                }
            };
            for (s, p) in sum.iter_mut().zip(leaf) {
                *s += p;
            }
        }
        sum.map(|s| s / self.trees.len() as f64)
    }
}

pub fn argmax(p: &Probabilities) -> usize {
    (1..N_CLASSES).fold(0, |best, i| if p[i] > p[best] { i } else { best })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::demo;

    #[test]
    fn probabilities_sum_to_one() {
        let p = Forest::embedded().predict(&[0.0; N_FEATURES]);
        assert!((p.iter().sum::<f64>() - 1.0).abs() < 1e-6);
    }

    #[test]
    fn demo_flows_are_classified_like_in_spark() {
        let forest = Forest::embedded();
        let flows = demo::embedded_flows();
        let ok = flows.iter().filter(|f| argmax(&forest.predict(&f.features)) == f.label).count();
        assert!(ok as f64 / flows.len() as f64 > 0.98, "{ok} з {}", flows.len());
    }

    /// Повна звірка зі Spark: NETVARTA_TEST_DUMP=test.bin cargo test --release -- --ignored
    #[test]
    #[ignore]
    fn confusion_matrix_equals_spark() {
        let bytes = std::fs::read(std::env::var("NETVARTA_TEST_DUMP").unwrap()).unwrap();
        let forest = Forest::embedded();
        let mut cm = [[0u64; N_CLASSES]; N_CLASSES];
        for f in demo::parse_flows(&bytes) {
            cm[f.label][argmax(&forest.predict(&f.features))] += 1;
        }
        let info: serde_json::Value = serde_json::from_str(include_str!("../assets/model_info.json")).unwrap();
        let spark: [[u64; N_CLASSES]; N_CLASSES] = serde_json::from_value(info["confusion"].clone()).unwrap();
        assert_eq!(cm, spark);
    }
}
