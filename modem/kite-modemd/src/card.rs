// SPDX-License-Identifier: GPL-2.0-or-later
//! The contacts on the SIM card, read one after the other when somebody asks for them.
//!
//! The message (SEC_RSIM_ACCESS, {command, file, p1, p2, p3} and {sw1, sw2, length, data})
//! is libsamsung-ipc's, sec.h; oFono's samsungipcmodem (sim.c) and Replicant's samsung-ril
//! (sim.c, for Android's RIL_REQUEST_SIM_IO) read cards of Galaxy phones with it, and leave
//! out where the file lies, as this does. The file is EF_ADN of 3GPP TS 31.102, 4.4.2.3, and
//! TS 51.011, 10.5.1. Nothing here can write: there are two commands, and both read.

/// EF_ADN, "abbreviated dialling numbers"
const ADN: u16 = 0x6f3a;
const GET_RESPONSE: u8 = 0xc0;
const READ_RECORD: u8 = 0xb2;
/// p2 of READ_RECORD: p1 is the record's number
const ABSOLUTE: u8 = 4;
/// Behind the name: length, kind, ten bytes of digits, and two references
const NUMBER: usize = 14;

pub struct Card {
    /// a record's length, how many there are, and the one that was asked for; 0: how the file is
    record: u8,
    count: u8,
    at: u8,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Answer {
    /// ask for this next; a contact that was in the answer
    Next([u8; 6], Option<Vec<u8>>),
    /// that was the last one
    End(Option<Vec<u8>>),
    No,
}

fn request(command: u8, p1: u8, p2: u8, p3: u8) -> [u8; 6] {
    let [lo, hi] = ADN.to_le_bytes();
    [command, lo, hi, p1, p2, p3]
}

/// (length of a record, how many) from what the card says of the file: a USIM's list
/// (0x62; tag 0x82: kind, coding, length, count) or an old SIM's fixed fields.
fn shape(d: &[u8]) -> Option<(u8, u8)> {
    if d.first() == Some(&0x62) {
        let mut rest = d.get(2..)?;
        while let [tag, len, more @ ..] = rest {
            let len = usize::from(*len);
            if let (0x82, Some([_, _, 0, record, count, ..])) = (*tag, more.get(..len)) {
                return Some((*record, *count));
            }
            rest = more.get(len..)?;
        }
        return None;
    }
    let size = u16::from_be_bytes([*d.get(2)?, *d.get(3)?]);
    let record = *d.get(14)?;
    if *d.get(13)? != 1 || record == 0 {
        return None; // not one of records of one length
    }
    Some((record, u8::try_from(size / u16::from(record)).ok()?))
}

impl Card {
    pub fn new() -> (Card, [u8; 6]) {
        (Card { record: 0, count: 0, at: 0 }, request(GET_RESPONSE, 0, 0, 15))
    }

    pub fn answer(&mut self, d: &[u8]) -> Answer {
        let [sw1, _, len, data @ ..] = d else { return Answer::No };
        let data = data.get(..usize::from(*len)).unwrap_or(&[]);
        if !matches!(*sw1, 0x90..=0x92 | 0x9f) {
            return Answer::No;
        }
        let mut found = None;
        if self.at == 0 {
            match shape(data) {
                Some((record, count)) if usize::from(record) >= NUMBER && count > 0 => (self.record, self.count) = (record, count),
                _ => return Answer::No,
            }
        } else if data.len() == usize::from(self.record) {
            // 0xff: nobody lives here
            let used = |b: &u8| *b != 0xff;
            let (name, number) = data.split_at(data.len() - NUMBER);
            if name.iter().any(used) || number.first().is_some_and(used) {
                found = Some(data.to_vec());
            }
        }
        if self.at == self.count {
            return Answer::End(found);
        }
        self.at += 1;
        Answer::Next(request(READ_RECORD, self.at, ABSOLUTE, self.record), found)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_kinds_of_cards() {
        // file 6f3a, 32 bytes a record, 250 of them
        let usim = [0x62, 0x12, 0x82, 5, 0x42, 0x21, 0, 32, 250, 0x83, 2, 0x6f, 0x3a, 0x8a, 1, 5, 0x80, 2, 0x1f, 0x40];
        assert_eq!(shape(&usim), Some((32, 250)));
        let sim = [0, 0, 0x1f, 0x40, 0x6f, 0x3a, 4, 0, 0x11, 0, 0x22, 1, 2, 1, 32];
        assert_eq!(shape(&sim), Some((32, 250)));
        // a file without records, half an answer, none
        assert_eq!(shape(&[0x62, 6, 0x82, 2, 0x41, 0x21, 0x83, 0]), None);
        for n in 0..usim.len() {
            assert!(shape(&usim[..n]).is_none_or(|s| s == (32, 250)));
        }
        for n in 0..sim.len() {
            assert_eq!(shape(&sim[..n]), None);
        }
    }
}
