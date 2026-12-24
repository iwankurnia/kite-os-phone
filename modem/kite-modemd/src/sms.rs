// SPDX-License-Identifier: GPL-2.0-or-later
//! Received texts wait here until ModemManager deletes them: one file each, as
//! the modem has forgotten a text once it was told that it arrived.

use crate::store::write_file;
use crate::text::{hex, unhex};
use std::collections::BTreeMap;
use std::fs;
use std::io;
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

pub struct Texts {
    dir: PathBuf,
    pub all: BTreeMap<u16, Text>,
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
        Ok(Texts { dir, all })
    }

    /// The same texts for another `Modem`; this one is left without any.
    pub fn take(&mut self) -> Texts {
        Texts { dir: self.dir.clone(), all: std::mem::take(&mut self.all) }
    }

    fn save(&self, n: u16) -> io::Result<()> {
        let t = &self.all[&n];
        write_file(&self.dir.join(n.to_string()), format!("{} {}\n", u8::from(t.read), hex(&t.pdu)).as_bytes())
    }

    /// Returns its number once it is safely on the disk.
    pub fn add(&mut self, pdu: Vec<u8>) -> io::Result<u16> {
        let n = (1..=CAPACITY)
            .find(|n| !self.all.contains_key(n))
            .ok_or_else(|| io::Error::new(io::ErrorKind::Other, "no room for another text"))?;
        self.all.insert(n, Text { read: false, pdu });
        if let Err(e) = self.save(n) {
            self.all.remove(&n);
            return Err(e);
        }
        Ok(n)
    }

    pub fn mark_read(&mut self, n: u16) {
        if let Some(t) = self.all.get_mut(&n).filter(|t| !t.read) {
            t.read = true;
            let _ = self.save(n);
        }
    }

    pub fn delete(&mut self, n: u16) {
        if self.all.remove(&n).is_some() {
            let _ = fs::remove_file(self.dir.join(n.to_string()));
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
        assert!(!valid_pdu(&[]) && !valid_pdu(&[1, 2]) && !valid_pdu(&[12; 20]));
    }
}
