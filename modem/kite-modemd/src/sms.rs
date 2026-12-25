// SPDX-License-Identifier: GPL-2.0-or-later
//! Received texts wait here until ModemManager deletes them: one file each, as
//! the modem has forgotten a text once it was told that it arrived.

use crate::store::write_file;
use crate::text::{hex, unhex};
use std::collections::BTreeMap;
use std::fs;
use std::io::{self, Write};
use std::path::PathBuf;

/// What ModemManager is told; the files themselves are small.
pub const CAPACITY: u16 = 255;

pub struct Text {
    pub read: bool,
    /// service centre (length, type, digits) and the message itself
    pub pdu: Vec<u8>,
}

impl Text {
    /// The length AT commands speak of: without the service centre
    pub fn tpdu_len(&self) -> usize {
        self.pdu.len() - 1 - usize::from(self.pdu[0])
    }
}

/// A service centre address of a possible length, and something after it
pub fn valid_pdu(p: &[u8]) -> bool {
    p.first().is_some_and(|&n| n <= 11 && p.len() > usize::from(n) + 2)
}

/// A piece of a long text (3GPP TS 23.040, 9.2.3.24.1): the header in front of its
/// words counts the pieces.
fn is_piece(pdu: &[u8]) -> bool {
    let look = || -> Option<bool> {
        let t = pdu.get(1 + usize::from(*pdu.first()?)..)?;
        // {type, sender: digits, kind, half a byte each; protocol, coding, time[7], length}
        let head = 3 + usize::from(*t.get(1)?).div_ceil(2) + 2 + 7 + 1;
        if t.first()? & 0x40 == 0 {
            return Some(false);
        }
        let mut h = t.get(head + 1..head + 1 + usize::from(*t.get(head)?))?;
        while let [kind, len, rest @ ..] = h {
            if matches!((kind, len), (0, 3) | (8, 4)) {
                return Some(true);
            }
            h = rest.get(usize::from(*len)..)?;
        }
        Some(false)
    };
    look().unwrap_or(false)
}

pub struct Texts {
    dir: PathBuf,
    pub all: BTreeMap<u16, Text>,
    /// the number given out last
    last: u16,
}

impl Texts {
    pub fn open(dir: PathBuf) -> io::Result<Texts> {
        fs::create_dir_all(&dir)?;
        let mut all = BTreeMap::new();
        for e in fs::read_dir(&dir)?.flatten() {
            let Some(n) = e.file_name().to_str().and_then(|n| n.parse::<u16>().ok()) else {
                continue;
            };
            // "0 <hex>" new, "1 <hex>" read
            let Ok(s) = fs::read_to_string(e.path()) else { continue };
            let Some((read, pdu)) = s.trim().split_once(' ') else { continue };
            if let Some(pdu) = unhex(pdu).filter(|p| valid_pdu(p)) {
                all.insert(n, Text { read: read == "1", pdu });
            }
        }
        let last = all.keys().next_back().copied().unwrap_or(0);
        Ok(Texts { dir, all, last })
    }

    /// The same texts for another `Modem`; this one is left without any.
    pub fn take(&mut self) -> Texts {
        Texts { dir: self.dir.clone(), all: std::mem::take(&mut self.all), last: self.last }
    }

    fn save(&self, n: u16) -> io::Result<()> {
        let t = &self.all[&n];
        write_file(&self.dir.join(n.to_string()), format!("{} {}\n", u8::from(t.read), hex(&t.pdu)).as_bytes())
    }

    /// Returns its number once it is safely on the disk. A number is not given out again
    /// for a long time: ModemManager may still have the text that had it.
    pub fn add(&mut self, pdu: Vec<u8>) -> io::Result<u16> {
        if self.all.len() >= CAPACITY.into() && !self.drop_piece() {
            return Err(io::Error::other("no room for another text"));
        }
        let mut n = self.last;
        loop {
            n = if n == u16::MAX { 1 } else { n + 1 };
            if !self.all.contains_key(&n) {
                break;
            }
        }
        self.last = n;
        self.all.insert(n, Text { read: false, pdu });
        if let Err(e) = self.save(n) {
            self.all.remove(&n);
            return Err(e);
        }
        Ok(n)
    }

    /// Pieces of long texts whose rest never came, or came twice, are never deleted by
    /// ModemManager: anybody could fill all places with them. The one that has waited
    /// longest makes room. A text that is whole is never dropped.
    fn drop_piece(&mut self) -> bool {
        let old = |t: &Text| t.read && is_piece(&t.pdu);
        let after = self.all.range(self.last.saturating_add(1)..).find(|(_, t)| old(t));
        let Some(n) = after.or_else(|| self.all.iter().find(|(_, t)| old(t))).map(|(n, _)| *n) else { return false };
        self.delete(n);
        true
    }

    pub fn mark_read(&mut self, n: u16) {
        if let Some(t) = self.all.get_mut(&n).filter(|t| !t.read) {
            t.read = true;
            let _ = self.save(n);
        }
    }

    pub fn delete(&mut self, n: u16) {
        if self.all.remove(&n).is_some() {
            let path = self.dir.join(n.to_string());
            // This folder is not encrypted (docs/ENCRYPTION.md): the words go before the
            // file does, so that nobody finds them in the free part of the storage
            if let Ok(mut f) = fs::OpenOptions::new().write(true).open(&path) {
                let size = f.metadata().map_or(0, |m| m.len().min(4096)) as usize;
                let _ = f.write_all(&vec![b'0'; size]).and_then(|()| f.sync_all());
            }
            let _ = fs::remove_file(path);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_texts() {
        let d = crate::store::tests::temp_dir("sms");
        let pdu = unhex("0791261100000000040B91261000000000F00000").unwrap();
        let mut t = Texts::open(d.join("sms")).unwrap();
        assert_eq!(t.add(pdu.clone()).unwrap(), 1);
        assert_eq!(t.add(pdu.clone()).unwrap(), 2);
        t.mark_read(1);
        t.delete(2);
        t.delete(9);
        fs::write(d.join("sms/7"), "garbage").unwrap();
        fs::write(d.join("sms/8"), "0 FF00").unwrap();
        let t = Texts::open(d.join("sms")).unwrap();
        assert_eq!(t.all.keys().copied().collect::<Vec<_>>(), [1]);
        assert!(t.all[&1].read && t.all[&1].pdu == pdu);
        assert_eq!(t.all[&1].tpdu_len(), pdu.len() - 8);
        // a number that was used is not used for the next one
        let mut t = t;
        let n = t.add(pdu.clone()).unwrap();
        t.delete(n);
        assert_eq!(t.add(pdu.clone()).unwrap(), n + 1);
        assert!(!valid_pdu(&[]) && !valid_pdu(&[1, 2]) && !valid_pdu(&[12; 20]));
    }

    #[test]
    fn pieces_do_not_fill_it() {
        let whole = unhex("0791261100000000040B91261000000000F00000222152900000000161").unwrap();
        // piece 1 of 2, with a number of one byte and of two
        let piece = unhex("0791261100000000440D91261000000000F0000022215290000000080500030702016100").unwrap();
        let wide = unhex("00440D91261000000000F00000222152900000000906080400070201610000").unwrap();
        assert!(is_piece(&piece) && is_piece(&wide) && !is_piece(&whole));
        for n in 0..piece.len() {
            is_piece(&piece[..n]);
        }
        let d = crate::store::tests::temp_dir("pieces");
        let mut t = Texts::open(d.join("sms")).unwrap();
        assert_eq!(t.add(whole.clone()).unwrap(), 1);
        t.mark_read(1);
        for _ in 1..CAPACITY {
            let n = t.add(piece.clone()).unwrap();
            t.mark_read(n);
        }
        // there is room for what is whole, and nothing whole is given up for it
        for n in 0..300 {
            assert_eq!(t.add(piece.clone()).unwrap(), 256 + n);
            t.mark_read(256 + n);
        }
        assert!(t.all.contains_key(&1) && !t.all.contains_key(&2) && t.all.len() == CAPACITY.into());
        t.all.clear();
        for _ in 0..CAPACITY {
            t.add(whole.clone()).unwrap();
        }
        assert!(t.add(whole).is_err());
        // round and round
        t.all.clear();
        t.last = u16::MAX - 1;
        assert_eq!((t.add(piece.clone()).unwrap(), t.add(piece).unwrap()), (u16::MAX, 1));
    }
}
