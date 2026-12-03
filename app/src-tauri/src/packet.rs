//! Розбір кадру до полів, потрібних для ознак з'єднання. Вміст (payload) не читається – лише його довжина.

use std::net::IpAddr;

pub const TCP: u8 = 6;
pub const UDP: u8 = 17;

pub mod flag {
    pub const FIN: u8 = 0x01;
    pub const SYN: u8 = 0x02;
    pub const RST: u8 = 0x04;
    pub const PSH: u8 = 0x08;
    pub const ACK: u8 = 0x10;
    pub const URG: u8 = 0x20;
    pub const ECE: u8 = 0x40;
    pub const CWR: u8 = 0x80;
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Packet {
    pub ts_us: i64,
    pub src: IpAddr,
    pub dst: IpAddr,
    pub src_port: u16,
    pub dst_port: u16,
    pub protocol: u8,
    pub payload: u32,
    /// Довжина TCP-заголовка; для UDP – None.
    pub tcp_header: Option<u32>,
    pub flags: u8,
    pub window: u16,
}

/// Типи каналу libpcap, які підтримуються.
#[derive(Clone, Copy, Debug)]
pub enum Link {
    Ethernet,
    Null,
    Raw,
}

impl Link {
    pub fn from_dlt(dlt: i32) -> Option<Self> {
        match dlt {
            1 => Some(Link::Ethernet),
            0 | 108 => Some(Link::Null),
            12 | 14 | 101 => Some(Link::Raw),
            _ => None,
        }
    }
}

fn be16(b: &[u8], at: usize) -> Option<u16> {
    Some(u16::from_be_bytes(b.get(at..at + 2)?.try_into().ok()?))
}

/// `data` – захоплений початок кадру, `frame_len` – його справжня довжина (з доповненням Ethernet, як у CICFlowMeter 2017).
pub fn parse(link: Link, data: &[u8], frame_len: u32, ts_us: i64) -> Option<Packet> {
    let mut ip = match link {
        Link::Ethernet => 14,
        Link::Null => 4,
        Link::Raw => 0,
    };
    if let Link::Ethernet = link {
        let mut ether = be16(data, 12)?;
        while ether == 0x8100 || ether == 0x88a8 {
            ether = be16(data, ip + 2)?;
            ip += 4;
        }
        if ether != 0x0800 && ether != 0x86dd {
            return None;
        }
    }
    let (src, dst, protocol, l4) = match data.get(ip)? >> 4 {
        4 => {
            let h = data.get(ip..ip + 20)?;
            let ihl = (h[0] & 0x0f) as usize * 4;
            if ihl < 20 || be16(h, 6)? & 0x1fff != 0 {
                return None; // хибний заголовок або не перший фрагмент
            }
            let addr = |at: usize| IpAddr::from(<[u8; 4]>::try_from(&h[at..at + 4]).unwrap());
            (addr(12), addr(16), h[9], ip + ihl)
        }
        6 => {
            let h = data.get(ip..ip + 40)?;
            let addr = |at: usize| IpAddr::from(<[u8; 16]>::try_from(&h[at..at + 16]).unwrap());
            (addr(8), addr(24), h[6], ip + 40)
        }
        _ => return None,
    };
    let (header, tcp_header, flags, window) = match protocol {
        TCP => {
            let h = data.get(l4..l4 + 20)?;
            let len = (h[12] >> 4) as u32 * 4;
            if len < 20 {
                return None;
            }
            (len, Some(len), h[13], be16(h, 14)?)
        }
        UDP => {
            data.get(l4..l4 + 8)?;
            (8, None, 0, 0)
        }
        _ => return None,
    };
    Some(Packet {
        ts_us,
        src,
        dst,
        src_port: be16(data, l4)?,
        dst_port: be16(data, l4 + 2)?,
        protocol,
        payload: frame_len.saturating_sub(l4 as u32 + header),
        tcp_header,
        flags,
        window,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn syn_frame() -> Vec<u8> {
        let mut f = vec![0u8; 60];
        f[12..14].copy_from_slice(&[0x08, 0x00]);
        f[14] = 0x45;
        f[23] = TCP;
        f[26..30].copy_from_slice(&[172, 16, 0, 1]);
        f[30..34].copy_from_slice(&[192, 168, 10, 50]);
        f[34..36].copy_from_slice(&46031u16.to_be_bytes());
        f[36..38].copy_from_slice(&21u16.to_be_bytes());
        f[46] = 0x60; // 24 байти TCP-заголовка, як у nmap
        f[47] = flag::SYN;
        f[48..50].copy_from_slice(&1024u16.to_be_bytes());
        f
    }

    #[test]
    fn nmap_syn_has_two_padding_bytes_like_in_dataset() {
        let p = parse(Link::Ethernet, &syn_frame(), 60, 1).unwrap();
        assert_eq!((p.payload, p.tcp_header, p.window, p.dst_port), (2, Some(24), 1024, 21));
        assert_eq!(p.src.to_string(), "172.16.0.1");
    }

    #[test]
    fn truncated_frames_never_panic() {
        let f = syn_frame();
        for n in 0..f.len() {
            for link in [Link::Ethernet, Link::Null, Link::Raw] {
                let _ = parse(link, &f[..n], n as u32, 0);
            }
        }
    }
}
