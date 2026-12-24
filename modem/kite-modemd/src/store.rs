// SPDX-License-Identifier: GPL-2.0-or-later
//! The modem's NV data (calibration, IMEI, settings), as copies.
//!
//! The daemon knows nothing of the EFS partition: `kite-modem-import` copies
//! `nv_data.bin` out of it (or out of a backup) once, and everything after that
//! happens to files in the state directory:
//!
//!   nv.orig      the imported file, never written again
//!   nv.bin       what the modem reads and writes
//!   nv.good      nv.bin as it was when the modem last found a network
//!   nv.journal   a write that is under way
//!
//! A write goes to the journal first and to nv.bin after it, each time all the
//! way to the disk. Whenever the power goes, nv.bin has either the old or the
//! new data once `open` has looked at the journal.

use crate::info;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::fs::{FileExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

const MAGIC: &[u8; 8] = b"KITENV1\n";
const HEAD: usize = 8 + 4 + 4 + 4;
/// More than any phone has; a sanity limit.
const NV_MAX: u64 = 16 << 20;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Source {
    Good,
    Orig,
}

pub struct Store {
    dir: PathBuf,
    nv: File,
    size: u64,
}

fn err(why: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why)
}

fn sync_dir(dir: &Path) -> io::Result<()> {
    File::open(dir)?.sync_all()
}

/// The CRC of zip and Ethernet, a bit at a time: it runs over a few hundred
/// kilobytes at each start of the modem and hardly ever after.
fn crc32(b: &[u8]) -> u32 {
    !b.iter().fold(!0u32, |crc, &x| {
        (0..8).fold(crc ^ u32::from(x), |c, _| if c & 1 != 0 { (c >> 1) ^ 0xedb8_8320 } else { c >> 1 })
    })
}

/// A file that appears complete or not at all.
pub fn write_file(path: &Path, data: &[u8]) -> io::Result<()> {
    let tmp = path.with_extension("tmp");
    let mut f = OpenOptions::new().write(true).create(true).truncate(true).mode(0o600).open(&tmp)?;
    f.write_all(data)?;
    f.sync_all()?;
    fs::rename(&tmp, path)?;
    sync_dir(path.parent().unwrap_or(Path::new(".")))
}

/// Take over the NV data of a phone. Refuses to replace what is there.
pub fn import(dir: &Path, from: &Path) -> io::Result<u64> {
    let orig = dir.join("nv.orig");
    if orig.exists() {
        return Err(io::Error::new(io::ErrorKind::AlreadyExists, "nv.orig is there already"));
    }
    let data = fs::read(from)?;
    if data.len() < 0x8_0000 || data.len() as u64 > NV_MAX {
        return Err(err("this is not the size of an nv_data.bin"));
    }
    if data.iter().all(|&b| b == data[0]) {
        return Err(err("the file is empty inside"));
    }
    let nv = dir.join("nv.bin");
    write_file(&nv, &data)?;
    // last: its presence says that the import is complete
    write_file(&orig, &data)?;
    fs::set_permissions(&orig, fs::Permissions::from_mode(0o400))?;
    if fs::read(&orig)? != data || fs::read(&nv)? != data {
        return Err(err("the copy differs from the file"));
    }
    Ok(data.len() as u64)
}

fn open_nv(dir: &Path) -> io::Result<File> {
    OpenOptions::new().read(true).write(true).open(dir.join("nv.bin"))
}

impl Store {
    pub fn open(dir: &Path) -> io::Result<Store> {
        if !dir.join("nv.orig").exists() {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                "no NV data imported yet, see kite-modem-import",
            ));
        }
        let nv = open_nv(dir)?;
        let size = nv.metadata()?.len();
        if size != fs::metadata(dir.join("nv.orig"))?.len() {
            return Err(err("nv.bin has not the size of nv.orig"));
        }
        let s = Store { dir: dir.into(), nv, size };
        s.replay()?;
        Ok(s)
    }

    pub fn size(&self) -> u64 {
        self.size
    }

    fn journal(&self) -> PathBuf {
        self.dir.join("nv.journal")
    }

    fn range(&self, offset: u32, len: usize) -> bool {
        u64::from(offset) + len as u64 <= self.size
    }

    /// Finish a write the power went away from.
    fn replay(&self) -> io::Result<()> {
        let j = match fs::read(self.journal()) {
            Ok(j) => j,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(()),
            Err(e) => return Err(e),
        };
        let word = |at: usize| crate::ipc::u32_at(&j, at).unwrap_or(0);
        let (offset, len, crc) = (word(8), word(12) as usize, word(16));
        if j.len() >= HEAD && &j[..8] == MAGIC && len == j.len() - HEAD && self.range(offset, len) {
            let data = &j[HEAD..];
            if crc32(data) == crc {
                self.nv.write_all_at(data, offset.into())?;
                self.nv.sync_data()?;
                info!("nv: finished an interrupted write");
            }
        }
        fs::remove_file(self.journal())?;
        sync_dir(&self.dir)
    }

    pub fn read(&self, offset: u32, len: usize) -> io::Result<Vec<u8>> {
        if !self.range(offset, len) {
            return Err(err("outside the NV data"));
        }
        let mut b = vec![0; len];
        self.nv.read_exact_at(&mut b, offset.into())?;
        Ok(b)
    }

    pub fn write(&self, offset: u32, data: &[u8]) -> io::Result<()> {
        if !self.range(offset, data.len()) {
            return Err(err("outside the NV data"));
        }
        // the modem writes a lot that is there already
        if self.read(offset, data.len())? == data {
            return Ok(());
        }
        let mut j = Vec::with_capacity(HEAD + data.len());
        j.extend_from_slice(MAGIC);
        j.extend_from_slice(&offset.to_le_bytes());
        j.extend_from_slice(&(data.len() as u32).to_le_bytes());
        j.extend_from_slice(&crc32(data).to_le_bytes());
        j.extend_from_slice(data);
        write_file(&self.journal(), &j)?;
        self.nv.write_all_at(data, offset.into())?;
        self.nv.sync_data()?;
        fs::remove_file(self.journal())
    }

    /// The modem works with what it has: remember it.
    pub fn mark_good(&self) -> io::Result<()> {
        let now = self.all()?;
        let good = self.dir.join("nv.good");
        if fs::read(&good).map(|old| old == now).unwrap_or(false) {
            return Ok(());
        }
        write_file(&good, &now)
    }

    fn all(&self) -> io::Result<Vec<u8>> {
        self.read(0, self.size as usize)
    }

    /// Go back to an older copy after starts that failed. False: there is none
    /// that differs from what was tried. The refused data stays as nv.bad.
    pub fn fall_back(&mut self, to: Source) -> io::Result<bool> {
        let name = match to {
            Source::Good => "nv.good",
            Source::Orig => "nv.orig",
        };
        let old = match fs::read(self.dir.join(name)) {
            Ok(d) if d.len() as u64 == self.size => d,
            Ok(_) => return Ok(false),
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(false),
            Err(e) => return Err(e),
        };
        let now = self.all()?;
        if now == old {
            return Ok(false);
        }
        write_file(&self.dir.join("nv.bad"), &now)?;
        write_file(&self.dir.join("nv.bin"), &old)?;
        self.nv = open_nv(&self.dir)?;
        Ok(true)
    }

    /// For the modem's memory
    pub fn reader(&self) -> io::Result<impl Read> {
        File::open(self.dir.join("nv.bin"))
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};

    pub fn temp_dir(what: &str) -> PathBuf {
        static N: AtomicU32 = AtomicU32::new(0);
        let n = N.fetch_add(1, Ordering::Relaxed);
        let d = std::env::temp_dir().join(format!("kite-modemd-{what}-{}-{n}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    pub fn imported(what: &str) -> (PathBuf, Vec<u8>) {
        let d = temp_dir(what);
        let nv: Vec<u8> = (0..0x10_0000u32).map(|i| (i ^ (i >> 9)) as u8).collect();
        fs::write(d.join("nv_data.bin"), &nv).unwrap();
        import(&d, &d.join("nv_data.bin")).unwrap();
        (d, nv)
    }

    #[test]
    fn crc() {
        assert_eq!(crc32(b"123456789"), 0xcbf4_3926);
    }

    #[test]
    fn import_once_and_only_nv() {
        let d = temp_dir("import");
        assert!(Store::open(&d).is_err());
        fs::write(d.join("f"), vec![1; 1000]).unwrap();
        assert!(import(&d, &d.join("f")).is_err());
        fs::write(d.join("f"), vec![0xff; 0x10_0000]).unwrap();
        assert!(import(&d, &d.join("f")).is_err());
        assert!(Store::open(&d).is_err());
        let (d, nv) = imported("import2");
        assert!(import(&d, &d.join("nv_data.bin")).is_err());
        assert_eq!(fs::read(d.join("nv.orig")).unwrap(), nv);
    }

    #[test]
    fn writes_stay_inside_and_off_the_original() {
        let (d, nv) = imported("write");
        let s = Store::open(&d).unwrap();
        s.write(0x8_0000, b"hello").unwrap();
        assert_eq!(s.read(0x8_0000, 5).unwrap(), b"hello");
        assert!(s.write(0xf_ffff, b"ab").is_err());
        assert!(s.write(u32::MAX, b"ab").is_err());
        assert!(s.read(u32::MAX, 2).is_err());
        assert_eq!(fs::read(d.join("nv.bin")).unwrap().len(), nv.len());
        assert_eq!(fs::read(d.join("nv.orig")).unwrap(), nv);
        assert!(!d.join("nv.journal").exists());
    }

    #[test]
    fn power_cuts() {
        let (d, nv) = imported("cut");
        let mut j = MAGIC.to_vec();
        j.extend_from_slice(&100u32.to_le_bytes());
        j.extend_from_slice(&5u32.to_le_bytes());
        j.extend_from_slice(&crc32(b"hello").to_le_bytes());
        j.extend_from_slice(b"hello");
        // between journal and nv.bin: the write is finished
        fs::write(d.join("nv.journal"), &j).unwrap();
        let s = Store::open(&d).unwrap();
        assert_eq!(s.read(100, 5).unwrap(), b"hello");
        assert!(!d.join("nv.journal").exists());
        // a journal that is not whole, or not one, is dropped
        s.write(100, &nv[100..105]).unwrap();
        drop(s);
        for cut in 0..j.len() {
            fs::write(d.join("nv.journal"), &j[..cut]).unwrap();
            assert_eq!(Store::open(&d).unwrap().read(100, 5).unwrap(), &nv[100..105]);
        }
        j[8..12].copy_from_slice(&0xf_fffeu32.to_le_bytes());
        fs::write(d.join("nv.journal"), &j).unwrap();
        Store::open(&d).unwrap();
        assert_eq!(fs::read(d.join("nv.bin")).unwrap(), nv);
    }

    #[test]
    fn falling_back() {
        let (d, nv) = imported("back");
        let mut s = Store::open(&d).unwrap();
        assert!(!s.fall_back(Source::Good).unwrap());
        assert!(!s.fall_back(Source::Orig).unwrap());
        s.write(0, b"good").unwrap();
        s.mark_good().unwrap();
        s.write(0, b"bad!").unwrap();
        assert!(s.fall_back(Source::Good).unwrap());
        assert_eq!(s.read(0, 4).unwrap(), b"good");
        assert_eq!(&fs::read(d.join("nv.bad")).unwrap()[..4], b"bad!");
        assert!(s.fall_back(Source::Orig).unwrap());
        assert_eq!(s.read(0, 4).unwrap(), &nv[..4]);
        s.write(0, b"next").unwrap();
        assert_eq!(fs::read(d.join("nv.orig")).unwrap(), nv);
    }
}
