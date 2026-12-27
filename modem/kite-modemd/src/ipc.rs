// SPDX-License-Identifier: GPL-2.0-or-later
//! Samsung's IPC messages, as they pass through /dev/umts_ipc0.
//!
//! Numbers, names and layouts are from libsamsung-ipc (Paul Kocialkowski,
//! Simon Busch and others, GPL-2.0-or-later), its branch shannon-lte-data for
//! the Galaxy J4, samsungipcd (GPL-2.0-or-later) and the notes of the Galaxy
//! S10 modem project (benoirczar-ml, GPL-2.0). SS_MANAGE_CALL, the emergency call's
//! type and SEC_LOCK_INFORMATION: what Samsung's own libsec-ril sends to the
//! Shannon of a Galaxy Tab S2 (elkir0/omarchy-tab-s2, ipc41_catalogue.md, GPL-2.0);
//! the first of them is also used on a Galaxy A22 (Dodaskot/a22x-mainline, GPL-2.0).
//! SEC_PHONE_LOCK, SEC_CHANGE_LOCKING_PW, NET_PLMN_LIST and NET_PLMN_SEL: libsamsung-ipc's sec.h and net.h, sent as
//! Replicant's samsung-ril does (sim.c, network.c); on older Samsung modems, not yet on a Shannon.
//! CALL_ECC_LIST: starbite-project/starbite, sbm_link.c, Galaxy S9.

// kinds of requests
pub const EXEC: u8 = 1;
pub const GET: u8 = 2;
pub const SET: u8 = 3;
// kinds of answers
pub const INDI: u8 = 1;
pub const RESP: u8 = 2;
pub const NOTI: u8 = 3;

pub const PWR_PHONE_PWR_UP: u16 = 0x0101;
pub const PWR_PHONE_PWR_OFF: u16 = 0x0102;
pub const PWR_PHONE_STATE: u16 = 0x0107;
pub const CALL_OUTGOING: u16 = 0x0201;
pub const CALL_INCOMING: u16 = 0x0202;
pub const CALL_RELEASE: u16 = 0x0203;
pub const CALL_ANSWER: u16 = 0x0204;
pub const CALL_STATUS: u16 = 0x0205;
pub const CALL_LIST: u16 = 0x0206;
pub const CALL_CONT_DTMF: u16 = 0x0208;
pub const CALL_ECC_LIST: u16 = 0x0216;
pub const SMS_SEND_MSG: u16 = 0x0401;
pub const SMS_INCOMING_MSG: u16 = 0x0402;
pub const SMS_DELIVER_REPORT: u16 = 0x0406;
pub const SMS_DEVICE_READY: u16 = 0x0407;
pub const SMS_SVC_CENTER_ADDR: u16 = 0x040a;
pub const SEC_PIN_STATUS: u16 = 0x0501;
pub const SEC_PHONE_LOCK: u16 = 0x0502;
pub const SEC_CHANGE_LOCKING_PW: u16 = 0x0503;
pub const SEC_RSIM_ACCESS: u16 = 0x0505;
pub const SEC_LOCK_INFORMATION: u16 = 0x0508;
pub const SEC_SIM_ICCID: u16 = 0x050c;
pub const DISP_RSSI_INFO: u16 = 0x0706;
pub const NET_PLMN_SEL: u16 = 0x0802;
pub const NET_SERVING_NETWORK: u16 = 0x0803;
pub const NET_PLMN_LIST: u16 = 0x0804;
pub const NET_REGIST: u16 = 0x0805;
pub const NET_SERVICE_DOMAIN_CONFIG: u16 = 0x0808;
pub const NET_IDENTITY: u16 = 0x080c;
pub const SND_SPKR_VOLUME_CTRL: u16 = 0x0901;
pub const SND_MIC_MUTE_CTRL: u16 = 0x0902;
pub const SND_AUDIO_PATH_CTRL: u16 = 0x0903;
pub const MISC_ME_IMSI: u16 = 0x0a02;
pub const MISC_ME_SN: u16 = 0x0a03;
pub const SS_MANAGE_CALL: u16 = 0x0c07;
pub const SS_USSD: u16 = 0x0c08;
pub const GPRS_DEFINE_PDP_CONTEXT: u16 = 0x0d01;
pub const GPRS_PDP_CONTEXT: u16 = 0x0d04;
pub const GPRS_IP_CONFIGURATION: u16 = 0x0d09;
pub const GPRS_CALL_STATUS: u16 = 0x0d10;
pub const GPRS_LTE_ATTACH_APN_INFO: u16 = 0x0d14;
pub const GEN_PHONE_RES: u16 = 0x8001;

pub const RES_OK: u16 = 0x8000;

pub const HEADER: usize = 7;

#[derive(Debug, PartialEq, Eq)]
pub struct Msg<'a> {
    /// Counts the sender's messages
    pub mseq: u8,
    /// The message this one answers
    pub aseq: u8,
    pub cmd: u16,
    pub kind: u8,
    pub data: &'a [u8],
}

impl<'a> Msg<'a> {
    pub fn parse(b: &'a [u8]) -> Option<Msg<'a>> {
        let len = u16_at(b, 0)? as usize;
        if len < HEADER || len > b.len() {
            return None;
        }
        Some(Msg {
            mseq: b[2],
            aseq: b[3],
            cmd: u16::from_be_bytes([b[4], b[5]]),
            kind: b[6],
            data: &b[HEADER..len],
        })
    }
}

pub fn build(mseq: u8, aseq: u8, cmd: u16, kind: u8, data: &[u8]) -> Vec<u8> {
    let len = (HEADER + data.len()) as u16;
    let mut m = Vec::with_capacity(HEADER + data.len());
    m.extend_from_slice(&len.to_le_bytes());
    m.extend_from_slice(&[mseq, aseq]);
    m.extend_from_slice(&cmd.to_be_bytes());
    m.push(kind);
    m.extend_from_slice(data);
    m
}

pub fn u16_at(b: &[u8], at: usize) -> Option<u16> {
    Some(u16::from_le_bytes(b.get(at..at + 2)?.try_into().ok()?))
}

pub fn u32_at(b: &[u8], at: usize) -> Option<u32> {
    Some(u32::from_le_bytes(b.get(at..at + 4)?.try_into().ok()?))
}

/// `s` in a field of `len` bytes, the rest 0; the last byte always is.
pub fn field(s: &[u8], len: usize) -> Vec<u8> {
    let mut f = s[..s.len().min(len - 1)].to_vec();
    f.resize(len, 0);
    f
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip() {
        let b = build(0x12, 0, NET_REGIST, GET, &[0xff, 3]);
        assert_eq!(b, [9, 0, 0x12, 0, 8, 5, 2, 0xff, 3]);
        let m = Msg::parse(&b).unwrap();
        assert_eq!((m.mseq, m.cmd, m.kind, m.data), (0x12, NET_REGIST, GET, &[0xff, 3][..]));
    }

    #[test]
    fn lengths_that_lie() {
        assert!(Msg::parse(&[]).is_none());
        assert!(Msg::parse(&[9]).is_none());
        assert!(Msg::parse(&[6, 0, 0, 0, 1, 1, 1]).is_none());
        assert!(Msg::parse(&[8, 0, 0, 0, 1, 1, 1]).is_none());
        assert!(Msg::parse(&[7, 0, 0, 0, 1, 1, 1, 9, 9]).unwrap().data.is_empty());
    }
}
