// SPDX-License-Identifier: GPL-2.0-or-later
//! The firmware image in the RADIO partition, and its way into the modem.
//!
//! The first 512 bytes are a table: {name[12], offset, load address, size,
//! crc, id} per part. BOOT, MAIN and NV are what the boot code for the Galaxy
//! S7 loads (libsamsung-ipc, herolte.c, toc.h); VSS is the voice software, which
//! a Galaxy S10 has as a part of its own. NV comes from our copy, not from here.

use crate::ipc::u32_at;
use std::io::{self, Read, Seek, SeekFrom};

const TOC: usize = 512;
const ENTRY: usize = 32;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Part {
    pub name: String,
    /// where in the image
    pub offset: u32,
    /// where in the modem's memory, counted from its start
    pub at: u32,
    pub size: u32,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Image {
    pub boot: Part,
    pub main: Part,
    pub nv: Part,
    pub voice: Option<Part>,
}

fn bad(why: String) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, format!("firmware image: {why}"))
}

impl Image {
    pub fn read(image: &mut impl Read) -> io::Result<Image> {
        let mut toc = [0; TOC];
        image.read_exact(&mut toc)?;
        let mut parts = Vec::new();
        for e in toc.chunks_exact(ENTRY) {
            if e[0] == 0 {
                break;
            }
            let name: Vec<u8> = e[..12].iter().copied().take_while(|&b| b != 0).collect();
            let word = |i: usize| u32_at(e, 12 + 4 * i).unwrap_or(0);
            parts.push(Part {
                name: name.escape_ascii().to_string(),
                offset: word(0),
                at: word(1),
                size: word(2),
            });
        }
        let base = parts
            .iter()
            .find(|p| p.name == "BOOT")
            .ok_or_else(|| bad("no BOOT part; is this the RADIO partition?".into()))?
            .at;
        let find = |name: &str| -> io::Result<Option<Part>> {
            let Some(p) = parts.iter().find(|p| p.name == name && p.size > 0) else {
                return Ok(None);
            };
            let at = p.at.checked_sub(base).ok_or_else(|| bad(format!("{name} lies before BOOT")))?;
            p.offset.checked_add(p.size).ok_or_else(|| bad(format!("{name} has no end")))?;
            at.checked_add(p.size).ok_or_else(|| bad(format!("{name} has no end")))?;
            Ok(Some(Part { at, ..p.clone() }))
        };
        let need = |name: &str| find(name)?.ok_or_else(|| bad(format!("no {name} part")));
        let image = Image { boot: need("BOOT")?, main: need("MAIN")?, nv: need("NV")?, voice: find("VSS")? };
        let mut order: Vec<&Part> = vec![&image.boot, &image.main, &image.nv];
        order.extend(&image.voice);
        order.sort_by_key(|p| p.at);
        if order.windows(2).any(|w| w[0].at + w[0].size > w[1].at) {
            return Err(bad("parts overlap".into()));
        }
        Ok(image)
    }

    /// Put everything where it belongs. `put(offset, bytes)` writes to the
    /// modem's memory, which refuses what lies outside.
    pub fn load(
        &self,
        image: &mut (impl Read + Seek),
        nv: &mut impl Read,
        mut put: impl FnMut(u64, &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut parts = vec![&self.boot, &self.main];
        parts.extend(&self.voice);
        for p in parts {
            image.seek(SeekFrom::Start(p.offset.into()))?;
            copy(&mut *image, p, &mut put)?;
        }
        // the file may be longer than what the modem wants, not shorter
        copy(nv, &self.nv, &mut put)
    }
}

fn copy(
    from: &mut impl Read,
    p: &Part,
    put: &mut impl FnMut(u64, &[u8]) -> io::Result<()>,
) -> io::Result<()> {
    let mut buf = vec![0; 256 << 10];
    let mut done = 0u32;
    while done < p.size {
        let n = buf.len().min((p.size - done) as usize);
        from.read_exact(&mut buf[..n]).map_err(|e| bad(format!("{} is cut short: {e}", p.name)))?;
        put(u64::from(p.at) + u64::from(done), &buf[..n])?;
        done += n as u32;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn entry(name: &str, offset: u32, at: u32, size: u32) -> Vec<u8> {
        let mut e = crate::ipc::field(name.as_bytes(), 12);
        for w in [offset, at, size, 0, 0] {
            e.extend_from_slice(&w.to_le_bytes());
        }
        e
    }

    fn image(entries: &[Vec<u8>]) -> Vec<u8> {
        let mut i = entries.concat();
        i.resize(512, 0);
        i.extend((0..100_000u32).map(|x| (x >> 3) as u8));
        i
    }

    fn a8() -> Vec<Vec<u8>> {
        vec![
            entry("TOC", 0, 0, 512),
            entry("BOOT", 0x200, 0x4000_0000, 0x1718),
            entry("MAIN", 0x1918, 0x4001_0000, 70_000),
            entry("NV", 0, 0x4060_0000, 1000),
            entry("OFFSET", 0, 0x40ff_ff00, 0x100),
        ]
    }

    #[test]
    fn loads_each_part_to_its_place() {
        let i = image(&a8());
        let img = Image::read(&mut &i[..]).unwrap();
        assert_eq!((img.main.at, img.main.size, img.voice.is_none()), (0x1_0000, 70_000, true));
        let nv = vec![7u8; 2000];
        let mut mem = vec![0u8; 0x70_0000];
        img.load(&mut Cursor::new(&i), &mut &nv[..], |at, b| {
            mem[at as usize..at as usize + b.len()].copy_from_slice(b);
            Ok(())
        })
        .unwrap();
        assert_eq!(mem[..0x1718], i[0x200..0x1918]);
        assert_eq!(mem[0x1_0000..0x1_0000 + 70_000], i[0x1918..0x1918 + 70_000]);
        assert_eq!(mem[0x60_0000..0x60_0000 + 1000], nv[..1000]);
        assert_eq!(mem[0x60_0000 + 1000], 0);
        assert!(img.load(&mut Cursor::new(&i), &mut &nv[..999], |_, _| Ok(())).is_err());
    }

    #[test]
    fn refuses_nonsense() {
        assert!(Image::read(&mut &[0u8; 100][..]).is_err());
        assert!(Image::read(&mut &image(&[])[..]).is_err());
        for (k, e) in [
            (1, entry("BOOT", 0x200, 0x4000_0000, 0)),
            (2, entry("MAIN", 0x1918, 0x3fff_0000, 100)),
            (2, entry("MAIN", 0x1918, 0x4000_1000, 100)),
            (2, entry("MAIN", 0xffff_ff00, 0x4001_0000, 0x200)),
            (3, entry("NX", 0, 0x4060_0000, 1000)),
        ] {
            let mut es = a8();
            es[k] = e;
            assert!(Image::read(&mut &image(&es)[..]).is_err(), "{k}");
        }
    }
}
