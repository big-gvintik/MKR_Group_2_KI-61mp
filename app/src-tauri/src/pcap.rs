//! Мінімальна прив'язка до libpcap (macOS) / Npcap (Windows). Бібліотека завантажується динамічно, тому застосунок
//! запускається і без неї – демо-режим працює завжди.

use crate::packet::{self, Link, Packet};
use libloading::{Library, Symbol};
use serde::Serialize;
use std::ffi::{c_char, c_int, c_uchar, c_uint, c_void, CStr, CString};
use std::ptr;

/// Достатньо для Ethernet + VLAN + IPv6 + TCP з опціями; вміст пакетів не захоплюється навмисно.
const SNAPLEN: c_int = 160;
const READ_TIMEOUT_MS: c_int = 200;
const ERRBUF: usize = 256;
const LOOPBACK: c_uint = 1;

#[repr(C)]
struct PcapIf {
    next: *mut PcapIf,
    name: *const c_char,
    description: *const c_char,
    addresses: *mut PcapAddr,
    flags: c_uint,
}

#[repr(C)]
struct PcapAddr {
    next: *mut PcapAddr,
    addr: *const c_uchar,
    _netmask: *const c_void,
    _broadaddr: *const c_void,
    _dstaddr: *const c_void,
}

#[repr(C)]
#[cfg(windows)]
struct Timeval {
    sec: i32,
    usec: i32,
}
#[repr(C)]
#[cfg(not(windows))]
struct Timeval {
    sec: i64,
    usec: i32,
}

#[repr(C)]
struct PktHdr {
    ts: Timeval,
    caplen: c_uint,
    len: c_uint,
}

#[repr(C)]
#[derive(Default)]
struct PcapStat {
    recv: c_uint,
    drop: c_uint,
    ifdrop: c_uint,
    _windows_extra: [c_uint; 4],
}

#[derive(Serialize, Clone)]
pub struct Interface {
    pub name: String,
    pub title: String,
    pub addresses: Vec<String>,
}

pub struct Pcap(Library);

#[derive(Debug)]
pub enum Error {
    /// Немає Npcap / libpcap.
    Missing,
    /// Немає прав на захоплення (або інша помилка відкриття) – текст від бібліотеки.
    Open(String),
}

impl Pcap {
    pub fn load() -> Result<Self, Error> {
        #[cfg(windows)]
        let lib = {
            use libloading::os::windows as win;
            // Npcap кладе DLL у System32\Npcap; шлях абсолютний, щоб не завантажити чужу бібліотеку з поточної теки
            let root = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
            let path = format!(r"{root}\System32\Npcap\wpcap.dll");
            unsafe { win::Library::load_with_flags(path, win::LOAD_WITH_ALTERED_SEARCH_PATH) }.map(Library::from)
        };
        #[cfg(not(windows))]
        let lib = unsafe { Library::new("/usr/lib/libpcap.A.dylib") };
        lib.map(Pcap).map_err(|_| Error::Missing)
    }

    unsafe fn sym<T>(&self, name: &[u8]) -> Result<Symbol<'_, T>, Error> {
        unsafe { self.0.get(name) }.map_err(|_| Error::Missing)
    }

    /// Інтерфейси з IP-адресою, без loopback; перший – найімовірніше основний.
    pub fn interfaces(&self) -> Result<Vec<Interface>, Error> {
        type FindAll = unsafe extern "C" fn(*mut *mut PcapIf, *mut c_char) -> c_int;
        type FreeAll = unsafe extern "C" fn(*mut PcapIf);
        let mut out = Vec::new();
        unsafe {
            let find: Symbol<FindAll> = self.sym(b"pcap_findalldevs\0")?;
            let free: Symbol<FreeAll> = self.sym(b"pcap_freealldevs\0")?;
            let mut err = [0 as c_char; ERRBUF];
            let mut head = ptr::null_mut();
            if find(&mut head, err.as_mut_ptr()) != 0 {
                return Err(Error::Open(text(err.as_ptr())));
            }
            let mut cur = head;
            while !cur.is_null() {
                let dev = &*cur;
                let addresses = ipv4_addresses(dev.addresses);
                if dev.flags & LOOPBACK == 0 && !addresses.is_empty() {
                    let name = text(dev.name);
                    let title = if dev.description.is_null() { name.clone() } else { text(dev.description) };
                    out.push(Interface { name, title, addresses });
                }
                cur = dev.next;
            }
            free(head);
        }
        // APIPA (169.254.x.x) означає, що інтерфейс не підключений
        out.sort_by_key(|i| i.addresses.iter().all(|a| a.starts_with("169.254.")));
        Ok(out)
    }

    pub fn open(self, device: &str) -> Result<Capture, Error> {
        type Open = unsafe extern "C" fn(*const c_char, c_int, c_int, c_int, *mut c_char) -> *mut c_void;
        type Datalink = unsafe extern "C" fn(*mut c_void) -> c_int;
        let name = CString::new(device).map_err(|e| Error::Open(e.to_string()))?;
        unsafe {
            let mut err = [0 as c_char; ERRBUF];
            let open: Symbol<Open> = self.sym(b"pcap_open_live\0")?;
            let handle = open(name.as_ptr(), SNAPLEN, 0, READ_TIMEOUT_MS, err.as_mut_ptr());
            if handle.is_null() {
                return Err(Error::Open(text(err.as_ptr())));
            }
            let next = *self.sym::<NextEx>(b"pcap_next_ex\0")?;
            let stats = *self.sym::<Stats>(b"pcap_stats\0")?;
            let close = *self.sym::<Close>(b"pcap_close\0")?;
            let dlt = self.sym::<Datalink>(b"pcap_datalink\0")?(handle);
            let Some(link) = Link::from_dlt(dlt) else {
                close(handle);
                return Err(Error::Open(format!("непідтримуваний тип каналу {dlt}")));
            };
            Ok(Capture { handle, next, stats, close, link, _lib: self })
        }
    }
}

type NextEx = unsafe extern "C" fn(*mut c_void, *mut *const PktHdr, *mut *const c_uchar) -> c_int;
type Stats = unsafe extern "C" fn(*mut c_void, *mut PcapStat) -> c_int;
type Close = unsafe extern "C" fn(*mut c_void);

pub struct Capture {
    handle: *mut c_void,
    next: NextEx,
    stats: Stats,
    close: Close,
    link: Link,
    _lib: Pcap, // бібліотека має жити довше за дескриптор
}

// Дескриптором користується лише один потік – той, якому його передано.
unsafe impl Send for Capture {}

pub enum Next {
    Packet { packet: Option<Packet>, bytes: u32 },
    Timeout,
    Closed(String),
}

impl Capture {
    pub fn next(&mut self) -> Next {
        let (mut hdr, mut data) = (ptr::null(), ptr::null());
        unsafe {
            match (self.next)(self.handle, &mut hdr, &mut data) {
                1 => {
                    let h = &*hdr;
                    let bytes = std::slice::from_raw_parts(data, h.caplen as usize);
                    let ts_us = h.ts.sec as i64 * 1_000_000 + h.ts.usec as i64;
                    Next::Packet { packet: packet::parse(self.link, bytes, h.len, ts_us), bytes: h.len }
                }
                0 => Next::Timeout,
                _ => Next::Closed("інтерфейс від'єднано".into()),
            }
        }
    }

    /// Пакети, які система не встигла передати застосунку.
    pub fn dropped(&self) -> u32 {
        let mut s = PcapStat::default();
        unsafe { (self.stats)(self.handle, &mut s) };
        s.drop
    }
}

impl Drop for Capture {
    fn drop(&mut self) {
        unsafe { (self.close)(self.handle) }
    }
}

unsafe fn text(p: *const c_char) -> String {
    unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()
}

unsafe fn ipv4_addresses(mut cur: *mut PcapAddr) -> Vec<String> {
    let mut out = Vec::new();
    while !cur.is_null() {
        let entry = unsafe { &*cur };
        if !entry.addr.is_null() {
            let b = unsafe { std::slice::from_raw_parts(entry.addr, 8) };
            // sockaddr: Windows – family u16; macOS – len u8, family u8
            let family = if cfg!(windows) { b[0] } else { b[1] };
            if family == 2 {
                out.push(std::net::Ipv4Addr::new(b[4], b[5], b[6], b[7]).to_string());
            }
        }
        cur = entry.next;
    }
    out
}
