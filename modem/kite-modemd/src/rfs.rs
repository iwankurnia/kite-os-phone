// SPDX-License-Identifier: GPL-2.0-or-later
//! The modem's files ("RFS", /dev/umts_rfs0).
//!
//! A byte stream of {u32 length, u8 command, u8 id, ...}, all lengths included.
//! Two commands touch data, both the NV copy. For the others the modem is told
//! that there is no such file, which is what a Galaxy S10 lives well with; a
//! command whose answer nobody has seen is written to the log and not answered.
//!
//! Formats: libsamsung-ipc rfs.h and, for the answers to 0x02, 0x0b and 0x11,
//! cp-modemd.py of the Galaxy S10 modem project.

use crate::info;
use crate::ipc::u32_at;
use crate::store::Store;

const NV_READ: u8 = 0x01;
const NV_WRITE: u8 = 0x02;
const UNLINK: u8 = 0x0b;
const OPEN: u8 = 0x11;

const HEAD: usize = 6;
const MAX: usize = 4 << 20;
const ENOENT: i32 = 2;

#[derive(Default)]
pub struct Rfs {
    buf: Vec<u8>,
    told: [bool; 32],
}

fn answer(cmd: u8, id: u8, body: &[u8]) -> Vec<u8> {
    let mut a = ((HEAD + body.len()) as u32).to_le_bytes().to_vec();
    a.extend_from_slice(&[cmd, id]);
    a.extend_from_slice(body);
    a
}

impl Rfs {
    pub fn new() -> Rfs {
        Rfs::default()
    }

    /// The modem starts anew: half a message of the last run is worthless.
    pub fn reset(&mut self) {
        self.buf = Vec::new();
    }

    /// Bytes from the modem in, answers out.
    pub fn feed(&mut self, bytes: &[u8], store: &Store) -> Vec<Vec<u8>> {
        let mut out = Vec::new();
        self.buf.extend_from_slice(bytes);
        let mut at = 0;
        while let Some(len) = u32_at(&self.buf, at) {
            let len = len as usize;
            if !(HEAD..=MAX).contains(&len) {
                info!("rfs: a message of {len} bytes; dropping what has come in");
                self.buf.clear();
                at = 0;
                break;
            }
            if self.buf.len() - at < len {
                break;
            }
            if let Some(a) = one(&self.buf[at..at + len], store, &mut self.told) {
                out.push(a);
            }
            at += len;
        }
        self.buf.drain(..at);
        if self.buf.is_empty() {
            // the NV data comes in large pieces, once: do not keep the room
            self.buf = Vec::new();
        }
        out
    }
}

/// {done, offset, length}, the start of both answers about NV data
fn nv_head(body: &[u8], ok: bool) -> Vec<u8> {
    let mut a = vec![u8::from(ok)];
    a.extend_from_slice(body.get(..8).unwrap_or(&[0; 8]));
    a
}

fn one(msg: &[u8], store: &Store, told: &mut [bool; 32]) -> Option<Vec<u8>> {
    let (cmd, id, body) = (msg[4], msg[5], &msg[HEAD..]);
    match cmd {
        NV_READ => {
            let (offset, len) = (u32_at(body, 0)?, u32_at(body, 4)? as usize);
            let data = if len <= MAX - 64 { store.read(offset, len).ok() } else { None };
            let mut a = nv_head(body, data.is_some());
            match data {
                Some(d) => a.extend_from_slice(&d),
                None => info!("rfs: refused to read {len} bytes at {offset:#x}"),
            }
            Some(answer(cmd, id, &a))
        }
        NV_WRITE => {
            let (offset, len) = (u32_at(body, 0)?, u32_at(body, 4)? as usize);
            let done = match body[8..].get(..len) {
                Some(data) => store.write(offset, data).map_err(|e| {
                    info!("rfs: writing {len} bytes at {offset:#x}: {e}");
                }),
                None => Err(()),
            }
            .is_ok();
            let mut a = nv_head(body, done);
            if !done {
                a[5..9].fill(0);
            }
            Some(answer(cmd, id, &a))
        }
        UNLINK | OPEN => {
            let at = if cmd == OPEN { 8 } else { 4 };
            let name: String = body
                .get(at..)
                .unwrap_or(&[])
                .iter()
                .take_while(|&&b| b != 0)
                .take(64)
                .map(|b| b.escape_ascii().to_string())
                .collect();
            info!("rfs: {} {name}: no such file", if cmd == OPEN { "open" } else { "unlink" });
            let mut a = (-1i32).to_le_bytes().to_vec();
            a.extend_from_slice(&ENOENT.to_le_bytes());
            Some(answer(cmd, id, &a))
        }
        _ => {
            if !std::mem::replace(&mut told[usize::from(cmd & 31)], true) {
                let head: String = body.iter().take(16).map(|b| format!(" {b:02x}")).collect();
                info!("rfs: unknown command {cmd:#04x}, {} bytes:{head}", body.len());
            }
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::store::tests::imported;

    fn request(cmd: u8, id: u8, words: &[u32], rest: &[u8]) -> Vec<u8> {
        let mut b: Vec<u8> = words.iter().flat_map(|w| w.to_le_bytes()).collect();
        b.extend_from_slice(rest);
        answer(cmd, id, &b)
    }

    #[test]
    fn nv_through_small_pieces() {
        let (d, _) = imported("rfs");
        let store = Store::open(&d).unwrap();
        let mut r = Rfs::new();
        let data: Vec<u8> = (0..106_526u32).map(|i| i as u8).collect();
        let mut stream = request(NV_WRITE, 7, &[0x8_0000, data.len() as u32], &data);
        stream.extend(request(NV_READ, 8, &[0x8_0000, 300], &[]));
        let mut out = Vec::new();
        for part in stream.chunks(2044) {
            out.extend(r.feed(part, &store));
        }
        assert_eq!(out.len(), 2);
        let want = [&[15, 0, 0, 0, 2, 7, 1][..], &0x8_0000u32.to_le_bytes(), &106_526u32.to_le_bytes()];
        assert_eq!(out[0], want.concat());
        assert_eq!(out[1][..7], [59, 1, 0, 0, 1, 8, 1]);
        assert_eq!(out[1][15..], data[..300]);
        assert_eq!(r.buf.capacity(), 0);
    }

    #[test]
    fn refuses() {
        let (d, nv) = imported("rfs2");
        let store = Store::open(&d).unwrap();
        let mut r = Rfs::new();
        // past the end, longer than the message, absurd
        let out = r.feed(&request(NV_WRITE, 1, &[0xf_fff0, 32], &[1; 32]), &store);
        assert_eq!((out[0][6], &out[0][11..15]), (0, &[0; 4][..]));
        assert_eq!(r.feed(&request(NV_WRITE, 1, &[0, 100], &[1; 32]), &store)[0][6], 0);
        assert_eq!(r.feed(&request(NV_READ, 1, &[0, u32::MAX], &[]), &store)[0].len(), 15);
        assert!(r.feed(&request(NV_READ, 1, &[0], &[]), &store).is_empty());
        assert_eq!(store.read(0, nv.len()).unwrap(), nv);
        // files are not there, whatever they are called
        let out = r.feed(&request(OPEN, 3, &[2, 13], b"../../etc/xy\0"), &store);
        assert_eq!(out[0], [14, 0, 0, 0, 0x11, 3, 255, 255, 255, 255, 2, 0, 0, 0]);
        assert_eq!(r.feed(&request(UNLINK, 4, &[4], b"abc\0"), &store)[0][4], UNLINK);
        assert!(r.feed(&request(0x06, 4, &[4], &[]), &store).is_empty());
        // nonsense lengths empty the buffer, and it goes on
        assert!(r.feed(&[5, 0, 0, 0, 1, 1, 1, 1], &store).is_empty());
        assert!(r.feed(&[0xff; 64], &store).is_empty());
        assert_eq!(r.feed(&request(UNLINK, 5, &[1], b"\0"), &store).len(), 1);
    }
}
