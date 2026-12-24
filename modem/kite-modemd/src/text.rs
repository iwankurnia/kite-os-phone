// SPDX-License-Identifier: GPL-2.0-or-later
//! Characters on the way between AT commands and the modem.

pub fn hex(b: &[u8]) -> String {
    use std::fmt::Write;
    let mut s = String::with_capacity(b.len() * 2);
    for x in b {
        let _ = write!(s, "{x:02X}");
    }
    s
}

pub fn unhex(s: &str) -> Option<Vec<u8>> {
    let s = s.as_bytes();
    if s.len() % 2 != 0 {
        return None;
    }
    let digit = |c: u8| (c as char).to_digit(16).map(|d| d as u8);
    s.chunks(2).map(|p| Some(digit(p[0])? << 4 | digit(p[1])?)).collect()
}

/// Seven bits per character, first character in the lowest bits.
pub fn gsm7_pack(septets: &[u8]) -> Vec<u8> {
    let (mut acc, mut n) = (0u32, 0);
    let mut out = Vec::with_capacity(septets.len() * 7 / 8 + 1);
    for &c in septets {
        acc |= u32::from(c & 0x7f) << n;
        n += 7;
        while n >= 8 {
            out.push(acc as u8);
            acc >>= 8;
            n -= 8;
        }
    }
    if n > 0 {
        out.push(acc as u8);
    }
    out
}

pub fn gsm7_unpack(b: &[u8]) -> Vec<u8> {
    let (mut acc, mut n) = (0u32, 0);
    let mut out = Vec::with_capacity(b.len() * 8 / 7);
    for &x in b {
        acc |= u32::from(x) << n;
        n += 8;
        while n >= 7 {
            out.push(acc as u8 & 0x7f);
            acc >>= 7;
            n -= 7;
        }
    }
    out
}

/// GSM 03.38, the default alphabet; index = septet. 0x1b starts an extension.
const GSM: &str = "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\u{1b}ÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";

pub fn gsm7_to_string(septets: &[u8]) -> String {
    let table: Vec<char> = GSM.chars().collect();
    let mut out = String::new();
    let mut it = septets.iter();
    while let Some(&c) = it.next() {
        if c != 0x1b {
            out.push(table[usize::from(c & 0x7f)]);
            continue;
        }
        match it.next() {
            Some(0x14) => out.push('^'),
            Some(0x28) => out.push('{'),
            Some(0x29) => out.push('}'),
            Some(0x2f) => out.push('\\'),
            Some(0x3c) => out.push('['),
            Some(0x3d) => out.push('~'),
            Some(0x3e) => out.push(']'),
            Some(0x40) => out.push('|'),
            Some(0x65) => out.push('€'),
            Some(&c) => out.push(table[usize::from(c & 0x7f)]),
            None => {}
        }
    }
    out
}

/// None if a character is not in the default alphabet.
pub fn string_to_gsm7(s: &str) -> Option<Vec<u8>> {
    s.chars().map(|c| GSM.chars().position(|g| g == c && c != '\u{1b}').map(|p| p as u8)).collect()
}

pub fn ucs2_to_string(b: &[u8]) -> String {
    let units: Vec<u16> = b.chunks_exact(2).map(|p| u16::from_be_bytes([p[0], p[1]])).collect();
    String::from_utf16_lossy(&units)
}

pub fn string_to_ucs2(s: &str) -> Vec<u8> {
    s.encode_utf16().flat_map(u16::to_be_bytes).collect()
}

/// A text of the network by its data coding scheme (3GPP TS 23.038, 5).
pub fn decode_dcs(dcs: u8, b: &[u8]) -> String {
    let alphabet = match dcs >> 4 {
        0..=3 if dcs == 0x11 => 2,
        4..=7 => dcs >> 2 & 3,
        9 => dcs >> 2 & 3,
        15 => dcs >> 2 & 1,
        _ => 0,
    };
    match alphabet {
        // 0x11 has a language in front of the text: two characters
        2 if dcs == 0x11 => ucs2_to_string(b.get(2..).unwrap_or(&[])),
        2 => ucs2_to_string(b),
        1 => b.iter().map(|&c| c as char).collect(),
        _ => {
            let mut s = gsm7_unpack(b);
            // eight characters fill seven bytes: the eighth may be padding
            if b.len() % 7 == 0 && s.last() == Some(&0x0d) {
                s.pop();
            }
            if b.len() % 7 != 0 && s.last() == Some(&0) {
                s.pop();
            }
            gsm7_to_string(&s)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hexadecimal() {
        assert_eq!(hex(&[0, 0xab]), "00AB");
        assert_eq!(unhex("00aB"), Some(vec![0, 0xab]));
        for bad in ["0", "0g", "é"] {
            assert_eq!(unhex(bad), None);
        }
    }

    #[test]
    fn alphabet() {
        assert_eq!(GSM.chars().count(), 128);
        assert_eq!(string_to_gsm7("@A a_€"), None);
        assert_eq!(string_to_gsm7("@A_"), Some(vec![0, 0x41, 0x11]));
        // 3GPP TS 23.038, 6.1.2.3: "*#06#" and a well-known one
        assert_eq!(gsm7_pack(&string_to_gsm7("hellohello").unwrap()), unhex("E8329BFD4697D9EC37").unwrap());
        for n in 0..40 {
            let s: Vec<u8> = (0..n).map(|i| (i * 11 % 127 + 1) as u8).collect();
            let back = gsm7_unpack(&gsm7_pack(&s));
            assert_eq!(back[..n], s[..]);
        }
    }

    #[test]
    fn schemes() {
        assert_eq!(decode_dcs(0x0f, &unhex("AA180C3602").unwrap()), "*100#");
        assert_eq!(decode_dcs(0x48, &unhex("00480069").unwrap()), "Hi");
        assert_eq!(decode_dcs(0x44, b"Hi"), "Hi");
        assert_eq!(gsm7_to_string(&[0x1b, 0x65, 0x1b]), "€");
        assert_eq!(ucs2_to_string(&[0, 0x48, 0xd8]), "H");
    }
}
