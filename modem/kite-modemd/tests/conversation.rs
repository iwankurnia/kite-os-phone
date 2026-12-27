// SPDX-License-Identifier: GPL-2.0-or-later
//! ModemManager's side and the modem's side of the conversation, both made up:
//! numbers, texts, networks and addresses belong to nobody.

use kite_modemd::config::{Config, Layout};
use kite_modemd::ipc::*;
use kite_modemd::modem::{Modem, Out, REGISTRATION_HOLD};
use kite_modemd::sms::Texts;
use kite_modemd::text::{gsm7_pack, unhex};
use std::sync::atomic::{AtomicU32, Ordering};

/// A modem that is particular about the length of messages, as the real ones are
struct Cp {
    layout: Layout,
    mseq: u8,
    radio: bool,
    pin: bool,
    data: bool,
    mute: Vec<u16>,
    refuse: Vec<u16>,
    /// the PIN was wrong too often
    puk: bool,
    tries: u8,
    /// the SIM card asks for its PIN when it starts, and what that is
    lock: bool,
    code: &'static str,
    /// the records of the SIM card's contacts
    contacts: Vec<Vec<u8>>,
    seen: Vec<(u16, u8, Vec<u8>)>,
}

/// Service centre +99 0000000000, sender +99 000000001
const TEXT: &str = "0791990000000000040B919900000000F10000208062917314080CC8F71D14969741F977FD07";
/// To +99 000000001; 14 bytes behind the empty service centre
const SUBMIT: (&[u8], &[u8]) = (b"0001000B919900000000F10000", b"01E1\x1a");

impl Cp {
    fn say(&mut self, aseq: u8, cmd: u16, kind: u8, data: &[u8]) -> Vec<u8> {
        self.mseq = self.mseq.wrapping_add(1);
        build(self.mseq, aseq, cmd, kind, data)
    }

    fn answer(&mut self, b: &[u8]) -> Vec<Vec<u8>> {
        let m = Msg::parse(b).expect("the daemon sends whole messages");
        self.seen.push((m.cmd, m.kind, m.data.to_vec()));
        if self.mute.contains(&m.cmd) {
            return vec![];
        }
        let d = m.data;
        let new = self.layout == Layout::S10;
        let fits = match (m.cmd, m.kind) {
            (GPRS_DEFINE_PDP_CONTEXT, SET) => d.len() == if new { 142 } else { 127 },
            (GPRS_PDP_CONTEXT, SET) => d.len() == if new { 247 } else { 103 },
            (GPRS_LTE_ATTACH_APN_INFO, SET) => d.len() == 194,
            (SMS_SEND_MSG, EXEC) => {
                let n = if new { 2 } else { 3 };
                usize::from(d[n]) == d.len() - n - 1 && d[n + 1] <= 11
            }
            (SEC_RSIM_ACCESS, _) => {
                // nothing but reading, of this file only
                assert!(m.kind == GET && d.len() == 6 && matches!(d[0], 0xc0 | 0xb2) && d[1..3] == [0x3a, 0x6f], "{d:x?}");
                !self.refuse.contains(&m.cmd)
            }
            _ if self.refuse.contains(&m.cmd) => false,
            (CALL_OUTGOING, EXEC) => d.len() == 92,
            (SS_MANAGE_CALL, SET) => d.len() == 85 && (1..=4).contains(&d[0]) && (d[0] == 3) == (d[1] != 0xff),
            (SEC_PIN_STATUS, SET) if self.puk => {
                // the new PIN, then the PUK
                d.len() == 19 && d[..3] == [3, 4, 8] && d[3..11] == *b"4321\0\0\0\0" && d[11..] == *b"12345678"
            }
            (SMS_DELIVER_REPORT, EXEC) => d.len() == 5 && d[4] == 0,
            (SEC_PIN_STATUS, SET) => d.len() == 19 && d.starts_with(&[3, 4, 0, b'1', b'2', b'3', b'4', 0]),
            (SEC_PHONE_LOCK, SET) => d.len() == 42 && d[0] == 3 && d[2] == 4 && d[3..].starts_with(self.code.as_bytes()),
            (SEC_CHANGE_LOCKING_PW, SET) => {
                d.len() == 81 && d[..3] == [3, 4, 4] && d[3..].starts_with(self.code.as_bytes()) && d[42..].starts_with(b"4321\0")
            }
            (NET_PLMN_SEL, SET) => d.len() == 8 && (d == b"\x0300102#\xff" || d == [2, 0, 0, 0, 0, 0, 0, 0xff]),
            _ => true,
        };
        let mut out = vec![];
        if m.kind != GET || (!fits && m.cmd == SEC_RSIM_ACCESS) {
            let code = if fits { RES_OK } else { 0x8001 };
            let [group, index] = m.cmd.to_be_bytes();
            let [lo, hi] = code.to_le_bytes();
            out.push(self.say(m.mseq, GEN_PHONE_RES, RESP, &[group, index, m.kind, lo, hi]));
            if !fits {
                if matches!(m.cmd, SEC_PIN_STATUS | SEC_PHONE_LOCK | SEC_CHANGE_LOCKING_PW) {
                    self.tries -= 1;
                }
                return out;
            }
        }
        let q = m.mseq;
        let radio = |on: bool| if on { 2 } else { 1 };
        match (m.cmd, m.kind) {
            (MISC_ME_SN, GET) => {
                let mut sn = vec![1, 17];
                sn.extend([b'0'; 17]);
                out.push(self.say(q, m.cmd, RESP, &sn));
            }
            (MISC_ME_IMSI, GET) => {
                let imsi = [&[15][..], b"001010000000000"].concat();
                out.push(self.say(q, m.cmd, RESP, &imsi));
            }
            (PWR_PHONE_STATE, GET) => out.push(self.say(q, m.cmd, RESP, &[radio(self.radio)])),
            (SEC_PIN_STATUS, GET) => {
                let s = if self.puk {
                    [1, 2]
                } else if self.pin {
                    [1, 1]
                } else {
                    [0x82, 0]
                };
                out.push(self.say(q, m.cmd, RESP, &s));
            }
            (SEC_PIN_STATUS, SET) => {
                (self.pin, self.puk) = (false, false);
                out.push(self.say(0, m.cmd, NOTI, &[0x82, 0]));
            }
            (SEC_LOCK_INFORMATION, GET) => {
                out.push(self.say(q, m.cmd, RESP, &[1, 3, if self.puk { 2 } else { 1 }, self.tries]));
            }
            (SEC_PHONE_LOCK, GET) => out.push(self.say(q, m.cmd, RESP, &[3, u8::from(self.lock)])),
            (SEC_PHONE_LOCK, SET) => self.lock = d[1] == 1,
            (SEC_CHANGE_LOCKING_PW, SET) => self.code = "4321",
            (NET_PLMN_LIST, GET) => {
                let list = [&[3][..], b"\x0300101#\x04\0\0", b"\x0200102#\x04\0\0", b"\x04001030\x04\0\0"].concat();
                out.push(self.say(q, m.cmd, RESP, &list));
            }
            (PWR_PHONE_STATE, EXEC) => {
                self.radio = d[0] == 2;
                let s = radio(self.radio);
                out.push(self.say(0, m.cmd, NOTI, &[s]));
                out.push(self.regist(2, s));
                out.push(self.regist(3, s));
                if self.radio {
                    out.push(self.say(0, DISP_RSSI_INFO, NOTI, &[71]));
                    let name = [&[1, 2][..], b"00101#", &[5], b"Test Net", &[0, 0]].concat();
                    out.push(self.say(0, NET_IDENTITY, NOTI, &name));
                }
            }
            (NET_SERVING_NETWORK, GET) => {
                let net = [&[0, 0, 2][..], b"00101#", &[0x34, 0x12, 0, 0x78, 0x56, 0x34, 2, 0xcd, 0xab]].concat();
                out.push(self.say(q, m.cmd, RESP, &net));
            }
            (SEC_RSIM_ACCESS, GET) => {
                let mut a = match (d[0], self.contacts.get(usize::from(d[3].wrapping_sub(1)))) {
                    _ if self.contacts.is_empty() => vec![0x6a, 0x82, 0],
                    (0xc0, _) => vec![0x90, 0, 11, 0x62, 9, 0x82, 5, 0x42, 0x21, 0, 28, self.contacts.len() as u8, 0x80, 0],
                    (_, Some(r)) if d[4..] == [4, 28] => [&[0x90, 0, 28][..], r].concat(),
                    _ => vec![0x6a, 0x83, 0],
                };
                a.resize(259, 0); // the real ones have a field of one length
                out.push(self.say(q, m.cmd, RESP, &a));
            }
            (SMS_SVC_CENTER_ADDR, GET) => {
                out.push(self.say(q, m.cmd, RESP, &[7, 0x91, 0x99, 0, 0, 0, 0, 0]));
            }
            (SMS_SEND_MSG, EXEC) => out.push(self.say(q, m.cmd, RESP, &[2, 0, 0, 42, 0])),
            (GPRS_PDP_CONTEXT, SET) => {
                self.data = d[0] == 1;
                if self.data {
                    let mut ip = vec![1, 7, 0, 10, 20, 30, 41, 192, 0, 2, 1, 192, 0, 2, 2];
                    ip.resize(51, 0);
                    out.push(self.say(0, GPRS_IP_CONFIGURATION, NOTI, &ip));
                } else {
                    out.push(self.say(0, GPRS_CALL_STATUS, NOTI, &[1, 3, 2, 0]));
                }
            }
            _ => {}
        }
        out
    }

    fn regist(&mut self, domain: u8, status: u8) -> Vec<u8> {
        self.say(0, NET_REGIST, NOTI, &[0x21, domain, status, 0, 0x34, 0x12, 0x78, 0x56, 0x34, 0x02, 0, 0xcd, 0xab])
    }
}

struct Phone {
    m: Modem,
    cp: Cp,
    now: u64,
    events: Vec<String>,
    good: u32,
}

impl Phone {
    fn with(layout: Layout) -> Phone {
        static N: AtomicU32 = AtomicU32::new(0);
        let n = N.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("kite-modemd-talk-{}-{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let cfg = Config {
            apn: "test.apn".into(),
            data_layout: Layout::J4,
            sms_layout: Layout::S10,
            ..Config::default()
        };
        Phone {
            m: Modem::new(cfg, Texts::open(dir).unwrap()),
            cp: Cp { layout, mseq: 0, radio: false, pin: false, data: false, mute: vec![], refuse: vec![], puk: false, tries: 3, lock: false, code: "1234", contacts: vec![], seen: vec![] },
            now: 0,
            events: vec![],
            good: 0,
        }
    }

    /// started, as far as ModemManager could be told
    fn started(layout: Layout) -> Phone {
        let mut p = Phone::with(layout);
        assert!(!p.m.ready);
        p.modem_says(PWR_PHONE_PWR_UP, &[]);
        p.modem_says(SMS_DEVICE_READY, &[]);
        assert!(p.m.ready);
        p
    }

    fn registered(layout: Layout) -> Phone {
        let mut p = Phone::started(layout);
        assert_eq!(p.at("AT+CFUN=1"), "OK");
        p
    }

    /// Hand messages to and fro until nobody has any more to say. Returns what
    /// went out to ModemManager.
    fn settle(&mut self, out: Vec<Out>) -> String {
        let mut at = String::new();
        let mut queue: std::collections::VecDeque<Out> = out.into();
        let mut turns = 0;
        while let Some(o) = queue.pop_front() {
            turns += 1;
            assert!(turns < 1000, "they never stop");
            match o {
                Out::Ipc(b) => {
                    for a in self.cp.answer(&b) {
                        queue.extend(self.m.ipc(self.now, &a));
                    }
                }
                Out::At(b) => at += &String::from_utf8(b).unwrap(),
                Out::Event(e) => self.events.push(e),
                Out::NvGood => self.good += 1,
            }
        }
        // \r\n...\r\n around each line
        at.split("\r\n").filter(|l| !l.is_empty()).collect::<Vec<_>>().join("|")
    }

    fn raw(&mut self, bytes: &[u8]) -> String {
        let o = self.m.at(self.now, bytes);
        self.settle(o)
    }

    fn at(&mut self, line: &str) -> String {
        self.raw(format!("{line}\r").as_bytes())
    }

    fn message(&mut self, b: &[u8]) -> String {
        let o = self.m.ipc(self.now, b);
        self.settle(o)
    }

    fn modem_says(&mut self, cmd: u16, data: &[u8]) -> String {
        let b = self.cp.say(0, cmd, NOTI, data);
        self.message(&b)
    }

    fn later(&mut self, ms: u64) -> String {
        self.now += ms;
        let o = self.m.tick(self.now);
        self.settle(o)
    }

    fn sent(&self, cmd: u16) -> Vec<&(u16, u8, Vec<u8>)> {
        self.cp.seen.iter().filter(|s| s.0 == cmd).collect()
    }
}

/// What ModemManager 1.24 asks a modem of its "mbm" plugin on the way to a
/// registered modem
#[test]
fn modemmanager_finds_a_modem() {
    let mut p = Phone::started(Layout::J4);
    for (ask, want) in [
        ("AT", "OK"),
        ("AT&F E0 V1 X4 &C1 +CMEE=1", "OK"),
        ("ATI", "Samsung Shannon 327AP|OK"),
        ("AT+GCAP", "+GCAP: +CGSM|OK"),
        ("AT+CGMI", "Samsung|OK"),
        ("AT*EMRDY?", "*EMRDY: 1|OK"),
        ("AT+CGSN", "000000000000000|OK"),
        ("AT+CPIN?", "+CPIN: READY|OK"),
        ("AT+CIMI", "001010000000000|OK"),
        ("AT+CSCS=?", "+CSCS: (\"IRA\",\"GSM\",\"UCS2\")|OK"),
        ("AT+CFUN=?", "+CFUN: (0,1,4),(0)|OK"),
        ("AT+CFUN?", "+CFUN: 4|OK"),
        ("AT+CSQ", "+CSQ: 99,99|OK"),
        ("AT+COPS?", "+COPS: 0|OK"),
        ("AT+CREG=2", "OK"),
        ("AT+CEREG=2", "OK"),
        ("AT+CEREG?", "+CEREG: 2,0|OK"),
        ("AT+CGDCONT=?", "+CGDCONT: (1-1),\"IP\",,,(0),(0)|OK"),
        ("AT+CLCK=?", "+CLCK: (\"SC\")|OK"),
        ("AT+CIND=?", "+CME ERROR: 4"),
        ("AT+CNMI=2,1,2,1,0", "OK"),
        ("nonsense", "+CME ERROR: 3"),
    ] {
        assert_eq!(p.at(ask), want, "{ask}");
    }
    // both messages an attach to LTE needs went out, once
    assert_eq!(p.sent(NET_SERVICE_DOMAIN_CONFIG).len(), 1);
    assert_eq!(p.sent(NET_SERVICE_DOMAIN_CONFIG)[0].2, [1]);
    let attach = &p.sent(GPRS_LTE_ATTACH_APN_INFO)[0].2;
    assert_eq!((&attach[..3], &attach[3..12], attach[192]), (&[1, 1, 2][..], &b"test.apn\0"[..], 2));

    let answer = p.at("AT+CFUN=1");
    assert!(answer.contains("OK"), "{answer}");
    assert!(answer.contains("+CREG: 1,\"ABCD\",\"02345678\",7"), "{answer}");
    assert!(answer.contains("+CEREG: 1,\"ABCD\",\"02345678\",7"), "{answer}");
    assert_eq!(p.good, 1);
    for (ask, want) in [
        ("AT+CFUN?", "+CFUN: 1|OK"),
        ("AT+CREG?", "+CREG: 2,1,\"ABCD\",\"02345678\",7|OK"),
        ("AT+CSQ", "+CSQ: 21,99|OK"),
        ("AT+COPS=3,2;+COPS?", "+COPS: 0,2,\"00101\",7|OK"),
        ("AT+COPS=3,0", "OK"),
        ("AT+COPS?", "+COPS: 0,0,\"Test Net\",7|OK"),
        ("AT+CFUN=1", "OK"),
    ] {
        assert_eq!(p.at(ask), want, "{ask}");
    }
    assert_eq!(p.sent(PWR_PHONE_STATE).iter().filter(|s| s.1 == EXEC).count(), 1);
}

#[test]
fn contacts_on_the_sim_card() {
    let mut p = Phone::registered(Layout::J4);
    let record = |name: &[u8], number: &[u8]| {
        let mut r = vec![0xff; 28];
        r[..name.len()].copy_from_slice(name);
        r[14..14 + number.len()].copy_from_slice(number);
        r
    };
    let ask = |p: &mut Phone| {
        p.events.clear();
        let o = p.m.command(p.now, "sim contacts");
        p.settle(o);
        p.events.clone()
    };
    // a card without that file
    assert_eq!(ask(&mut p), ["sim no"]);
    let (ada, bob) = (record(b"Ada", &[5, 0x91, 0x99, 0, 0, 0x10]), record(b"Bob", &[3, 0x81, 0x21, 0xf3]));
    p.cp.contacts = vec![ada.clone(), vec![0xff; 28], bob.clone()];
    let hex = |r: &[u8]| r.iter().map(|b| format!("{b:02X}")).collect::<String>();
    let want = [format!("sim contact {}", hex(&ada)), format!("sim contact {}", hex(&bob)), "sim end".into()];
    assert_eq!(ask(&mut p), want);
    assert_eq!(p.sent(SEC_RSIM_ACCESS).len(), 1 + 4);
    assert_eq!(p.m.next_timer(), None);
    // refused, silent, locked, or gone with the modem: always a word at the end
    p.cp.refuse = vec![SEC_RSIM_ACCESS];
    assert_eq!(ask(&mut p), ["sim no"]);
    p.cp.refuse.clear();
    p.cp.mute = vec![SEC_RSIM_ACCESS];
    assert!(ask(&mut p).is_empty());
    assert!(ask(&mut p).is_empty()); // twice is once
    p.later(10_000);
    assert_eq!(p.events, ["sim no"]);
    assert!(ask(&mut p).is_empty());
    let o = p.m.stopped(p.now);
    assert!(o.contains(&Out::Event("sim no".into())));
    let mut p = Phone::with(Layout::J4);
    assert_eq!(ask(&mut p), ["sim no"]);
    assert!(p.sent(SEC_RSIM_ACCESS).is_empty());
}

#[test]
fn a_short_loss_of_the_network_is_not_passed_on() {
    let mut p = Phone::registered(Layout::J4);
    p.at("AT+CEREG=1");
    let lost = p.cp.regist(3, 1);
    let back = p.cp.regist(3, 2);
    assert_eq!(p.message(&lost), "");
    assert_eq!(p.at("AT+CEREG?"), "+CEREG: 1,1|OK");
    assert_eq!(p.later(REGISTRATION_HOLD - 1), "");
    assert_eq!(p.message(&back), "");
    assert_eq!(p.later(REGISTRATION_HOLD), "");
    // one that lasts is
    assert_eq!(p.message(&lost), "");
    assert_eq!(p.later(REGISTRATION_HOLD), "+CEREG: 0");
    // coming back is news at once
    assert_eq!(p.message(&back), "+CEREG: 1");
    assert_eq!(p.m.next_timer(), None);
}

#[test]
fn data_up_and_down() {
    for layout in [Layout::J4, Layout::S10] {
        let mut p = Phone::registered(layout);
        assert_eq!(p.at("AT+CGDCONT=1,\"IP\",\"other.apn\""), "OK");
        assert_eq!(p.at("AT+CGDCONT=1,\"IP\",\"bad\\apn\""), "+CME ERROR: 4");
        assert_eq!(p.at("AT*ENAP=1,1"), "OK|*E2NAP: 1", "{layout:?}");
        assert_eq!(p.at("AT*ENAP?"), "*ENAP: 1|OK");
        assert_eq!(
            p.at("AT*E2IPCFG?"),
            "*E2IPCFG: (1,\"10.20.30.41\")(2,\"10.20.30.40\")(3,\"192.0.2.1\")(3,\"192.0.2.2\")|OK"
        );
        // an APN the attach was not made with is announced first
        assert_eq!(p.sent(GPRS_LTE_ATTACH_APN_INFO).last().unwrap().2[3..13], *b"other.apn\0");
        assert_eq!(p.m.next_timer(), None);
        assert_eq!(p.at("AT*ENAP=0"), "*E2NAP: 0|OK");
        assert!(!p.cp.data);
        assert_eq!(p.at("AT*E2IPCFG?"), "+CME ERROR: 3");
        // the layout that worked is remembered
        let n = p.sent(GPRS_DEFINE_PDP_CONTEXT).len();
        p.at("AT*ENAP=1,1");
        assert_eq!(p.sent(GPRS_DEFINE_PDP_CONTEXT).len(), n + 1);
        // the network ends it
        assert_eq!(p.modem_says(GPRS_CALL_STATUS, &[1, 3, 9, 0]), "*E2NAP: 0");
        // context 5 is somebody else's
        p.at("AT*ENAP=1,1");
        assert_eq!(p.modem_says(GPRS_CALL_STATUS, &[5, 3, 9, 0]), "");
        assert_eq!(p.at("AT*ENAP=1,2"), "+CME ERROR: 4");
    }
}

#[test]
fn data_that_does_not_come() {
    let mut p = Phone::registered(Layout::J4);
    p.cp.mute = vec![GPRS_PDP_CONTEXT];
    assert_eq!(p.at("AT*ENAP=1,1"), "OK");
    assert_eq!(p.at("AT*ENAP?"), "*ENAP: 2|OK");
    // the modem registers anew, which has eaten the request: it is repeated
    p.cp.mute.clear();
    let lost = p.cp.regist(3, 1);
    let back = p.cp.regist(3, 2);
    p.message(&lost);
    assert_eq!(p.message(&back), "*E2NAP: 1");
    p.at("AT*ENAP=0");
    // and one that is never answered ends
    p.cp.mute = vec![GPRS_PDP_CONTEXT];
    p.at("AT*ENAP=1,1");
    assert_eq!(p.later(60_000), "*E2NAP: 0");
    assert_eq!(p.at("AT*ENAP?"), "*ENAP: 0|OK");
}

#[test]
fn a_text_arrives() {
    let mut p = Phone::registered(Layout::J4);
    let pdu = unhex(TEXT).unwrap();
    let msg = [&[2, 1, 0xff, 0xff, 7, pdu.len() as u8][..], &pdu].concat();
    assert_eq!(p.modem_says(SMS_INCOMING_MSG, &msg), "+CMTI: \"ME\",1");
    // acknowledged with its own type and number, last byte 0
    assert_eq!(p.sent(SMS_DELIVER_REPORT)[0].2, [1, 0, 0, 7, 0]);
    let tpdu = pdu.len() - 8;
    assert_eq!(p.at("AT+CMGL=4"), format!("+CMGL: 1,0,,{tpdu}|{TEXT}|OK"));
    assert_eq!(p.at("AT+CMGL=0"), "OK");
    assert_eq!(p.at("AT+CMGR=1"), format!("+CMGR: 1,,{tpdu}|{TEXT}|OK"));
    assert_eq!(p.at("AT+CPMS=\"ME\",\"ME\",\"ME\""), "+CPMS: 1,255,1,255,1,255|OK");
    // it survives a crash of the modem
    assert!(p.m.stopped(0).is_empty());
    assert_eq!(p.m.texts.all.len(), 1);
    assert_eq!(p.at("AT+CMGD=1"), "OK");
    assert_eq!(p.at("AT+CMGR=1"), "+CMS ERROR: 321");
    // nonsense is refused, not kept
    assert_eq!(p.modem_says(SMS_INCOMING_MSG, &[2, 1, 0, 0, 8, 200, 1, 2, 3]), "");
    assert_eq!(p.sent(SMS_DELIVER_REPORT)[1].2, [1, 0x61, 0x80, 8, 0]);
    assert!(p.m.texts.all.is_empty());
}

#[test]
fn a_text_is_sent() {
    let whole = [SUBMIT.0, SUBMIT.1].concat();
    for layout in [Layout::S10, Layout::J4] {
        let mut p = Phone::registered(layout);
        assert_eq!(p.at("AT+CMGS=13"), "> ");
        assert_eq!(p.raw(&whole), "+CMS ERROR: 304");
        assert_eq!(p.at("AT+CMGS=14"), "> ");
        assert_eq!(p.raw(SUBMIT.0), "");
        assert_eq!(p.raw(SUBMIT.1), "+CMGS: 42|OK", "{layout:?}");
        // the service centre was put in front
        let sent = p.sent(SMS_SEND_MSG);
        let at = if layout == Layout::S10 { 3 } else { 4 };
        assert_eq!(sent.last().unwrap().2[at..at + 9], [7, 0x91, 0x99, 0, 0, 0, 0, 0, 1]);
        assert_eq!(sent.len(), if layout == Layout::S10 { 1 } else { 2 });
        // changed one's mind
        assert_eq!(p.at("AT+CMGS=14"), "> ");
        assert_eq!(p.raw(b"0001\x1b"), "OK");
    }
    // no answer at all: what comes in meanwhile waits
    let mut p = Phone::registered(Layout::S10);
    p.cp.mute = vec![SMS_SEND_MSG];
    p.at("AT+CMGS=14");
    assert_eq!(p.raw(&whole), "");
    assert_eq!(p.at("AT+CSQ"), "");
    assert_eq!(p.later(60_000), "+CMS ERROR: 332|+CSQ: 21,99|OK");
}

fn listed(id: u8, incoming: bool, state: u8, number: &[u8]) -> Vec<u8> {
    let mut l = vec![0, 1, id, if incoming { 2 } else { 1 }, state, 0, number.len() as u8, 0];
    l.extend_from_slice(number);
    l
}

#[test]
fn a_call_goes_out() {
    let mut p = Phone::registered(Layout::J4);
    assert_eq!(p.at("ATD+99900000001;"), "OK");
    assert_eq!(p.sent(CALL_OUTGOING)[0].2[..5], [0, 1, 0, 12, 0x11]);
    assert_eq!(p.sent(CALL_OUTGOING)[0].2[5..18], *b"+99900000001\0");
    p.modem_says(CALL_STATUS, &[0, 1, 0, 1, 0, 0]);
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,0,2,0,0,\"+99900000001\",145|OK");
    assert_eq!(p.at("AT+VTS=5"), "+CME ERROR: 3"); // nobody hears it yet
    p.modem_says(CALL_STATUS, &[0, 1, 0, 5, 0, 0]);
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,0,3,0,0,\"+99900000001\",145|OK");
    p.modem_says(CALL_STATUS, &[0, 1, 0, 3, 0, 0]);
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,0,0,0,0,\"+99900000001\",145|OK");
    assert_eq!(p.at("AT+VTS=5"), "OK");
    p.later(200);
    let tones: Vec<_> = p.sent(CALL_CONT_DTMF).iter().map(|s| s.2.clone()).collect();
    assert_eq!(tones, [vec![1, b'5'], vec![2, b'5']]);
    assert_eq!(p.at("AT+CHUP"), "OK");
    assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0, 4, 0, 5]), "NO CARRIER");
    assert_eq!(p.at("AT+CLCC"), "OK");
    assert_eq!(p.events, ["call start 1 out", "call active 1", "call end 1"]);
    assert_eq!(p.m.next_timer(), None);
    let long = format!("ATD{}", "0".repeat(41));
    for bad in ["ATD", "ATD+", "ATD12a", "ATD1+2", &long] {
        assert_eq!(p.at(bad), "+CME ERROR: 3", "{bad}");
    }
    assert_eq!(p.at("ATA"), "+CME ERROR: 3");
}

#[test]
fn a_call_comes_in() {
    let mut p = Phone::registered(Layout::J4);
    assert_eq!(p.modem_says(CALL_INCOMING, &[0, 1, 0x80, 1]), "RING");
    let list = [&[1][..], &listed(0x80, true, 5, b"99900000002")].concat();
    let b = p.cp.say(0, CALL_LIST, RESP, &list);
    assert_eq!(p.message(&b), "RING|+CLIP: \"99900000002\",129");
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,1,4,0,0,\"99900000002\",129|OK");
    assert_eq!(p.later(5000), "RING|+CLIP: \"99900000002\",129");
    assert_eq!(p.at("ATA"), "OK");
    p.modem_says(CALL_STATUS, &[0, 1, 0x80, 3, 0, 0]);
    assert_eq!(p.later(20_000), "");
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,1,0,0,0,\"99900000002\",129|OK");
    // the modem falls over in the middle of it
    let o = p.m.stopped(p.now);
    assert_eq!(p.settle(o), "NO CARRIER");
    assert_eq!(p.events, ["call start 1 in", "call active 1", "call end 1"]);
    assert_eq!(p.at("AT+CLCC"), "OK");
}

#[test]
fn two_calls_in_a_list_of_either_kind() {
    let (a, b) = (listed(0, false, 1, b"99900000001"), listed(1, true, 6, b"99900000002"));
    let nothing: &[u8] = &[];
    let empty: &[u8] = &[0; 7];
    let name: &[u8] = &[3, 0, b'A', b'n', b'n', 0, 0, 0, 0, 0];
    for between in [nothing, empty, name] {
        let mut p = Phone::registered(Layout::J4);
        let list = [&[2][..], &a, between, &b, between].concat();
        let m = p.cp.say(0, CALL_LIST, RESP, &list);
        p.message(&m);
        assert_eq!(
            p.at("AT+CLCC"),
            "+CLCC: 1,0,0,0,0,\"99900000001\",129|+CLCC: 2,1,5,0,0,\"99900000002\",129|OK",
            "{between:?}"
        );
    }
}

/// An answered call to +99900000001, the modem's number 0
fn talking() -> Phone {
    let mut p = Phone::registered(Layout::J4);
    p.at("ATD+99900000001;");
    p.modem_says(CALL_STATUS, &[0, 1, 0, 1, 0, 0]);
    p.modem_says(CALL_STATUS, &[0, 1, 0, 3, 0, 0]);
    p
}

fn list(p: &mut Phone, calls: &[Vec<u8>]) -> String {
    let all = [vec![calls.len() as u8], calls.concat()].concat();
    let b = p.cp.say(0, CALL_LIST, RESP, &all);
    p.message(&b)
}

const FIRST: &str = "+CLCC: 1,0,0,0,0,\"+99900000001\",145";
const SECOND: &str = "+CLCC: 2,1,5,0,0,\"99900000002\",129";

fn with_a_second_one() -> Phone {
    let mut p = talking();
    // not a word before its number is known: ModemManager does not take that later
    assert_eq!(p.modem_says(CALL_INCOMING, &[0, 1, 0x81, 1]), "");
    let calls = [listed(0, false, 1, b"99900000001"), listed(0x81, true, 6, b"99900000002")];
    assert_eq!(list(&mut p, &calls), "+CCWA: \"99900000002\",129,1");
    assert_eq!(list(&mut p, &calls), "");
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|{SECOND}|OK"));
    p
}

fn managed(p: &Phone) -> Vec<[u8; 2]> {
    p.sent(SS_MANAGE_CALL).iter().map(|s| [s.2[0], s.2[1]]).collect()
}

#[test]
fn a_second_call_is_taken_and_the_first_held() {
    let mut p = with_a_second_one();
    assert_eq!(p.at("AT+CHLD=2"), "OK");
    let held = FIRST.replace("1,0,0,0,0", "1,0,1,0,0");
    let taken = SECOND.replace("2,1,5,", "2,1,0,");
    assert_eq!(p.at("AT+CLCC"), format!("{held}|{taken}|OK"));
    // the modem is asked whether it is so
    let asked = p.sent(CALL_LIST).len();
    p.later(800);
    assert_eq!(p.sent(CALL_LIST).len(), asked + 1);
    // change, and change back
    assert_eq!(p.at("AT+CHLD=2"), "OK");
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|{}|OK", SECOND.replace("2,1,5,", "2,1,1,")));
    assert_eq!(p.at("AT+CHLD=2"), "OK");
    // the second one hangs up: "NO CARRIER" would end the first for ModemManager
    assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0x81, 4, 0, 5]), "");
    assert_eq!(p.at("AT+CLCC"), format!("{held}|OK"));
    assert_eq!(p.at("AT+CHLD=2"), "OK");
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|OK"));
    assert_eq!(p.at("AT+CHLD=11"), "OK");
    assert_eq!(p.sent(CALL_RELEASE).len(), 1);
    assert_eq!(p.at("AT+CLCC"), "OK"); // at once, not when the network has confirmed it
    assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0, 4, 0, 5]), "NO CARRIER");
    assert_eq!(managed(&p), [[4, 0xff]; 4]);
    assert_eq!(p.events, ["call start 1 out", "call active 1", "call start 2 in", "call active 2", "call end 2", "call end 1"]);
    assert_eq!(p.m.next_timer(), None);
}

#[test]
fn a_second_call_is_refused() {
    for how in ["AT+CHLD=12", "AT+CHLD=0", "AT+CHUP"] {
        let mut p = with_a_second_one();
        assert_eq!(p.at(how), "OK");
        assert_eq!(managed(&p), [[1, 0xff]], "{how}");
        assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|OK"));
        assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0x81, 4, 0, 5]), "");
        // ModemManager is late: nothing else ends in its place
        assert_eq!(p.at("AT+CHLD=12"), "OK");
        assert_eq!((managed(&p).len(), p.sent(CALL_RELEASE).len()), (1, 0));
    }
    // taken, and the first one ended
    let mut p = with_a_second_one();
    assert_eq!(p.at("AT+CHLD=1"), "OK");
    assert_eq!(managed(&p), [[2, 0xff]]);
    assert_eq!(p.at("AT+CLCC"), format!("{}|OK", SECOND.replace("2,1,5,", "2,1,0,")));
    // the network did not do it
    p.later(800);
    p.later(3000);
    list(&mut p, &[listed(0, false, 1, b"99900000001"), listed(0x81, true, 6, b"99900000002")]);
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|{SECOND}|OK"));
}

#[test]
fn a_second_call_goes_on_when_the_first_has_ended() {
    let mut p = with_a_second_one();
    assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0, 4, 0, 5]), "");
    assert_eq!(p.at("AT+CLCC"), format!("{}|OK", SECOND.replace("2,1,5,", "2,1,4,")));
    // it rings now; ModemManager reads that in the list, "RING" would be a new call to it
    assert_eq!(list(&mut p, &[listed(0x81, true, 5, b"99900000002")]), "");
    assert_eq!(p.at("AT+CLCC"), format!("{}|OK", SECOND.replace("2,1,5,", "2,1,4,")));
    assert_eq!(p.at("ATA"), "OK");
}

#[test]
fn a_modem_that_does_not_hold() {
    let mut p = with_a_second_one();
    p.cp.refuse.push(SS_MANAGE_CALL);
    assert_eq!(p.at("AT+CHLD=2"), "+CME ERROR: 3");
    // what ModemManager falls back to after AT+CHLD=1x would hit the wrong one
    assert_eq!(p.at("AT+CHUP"), "+CME ERROR: 3");
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|{SECOND}|OK"));
    p.later(6000);
    // the first one ends the old way
    assert_eq!(p.at("AT+CHLD=11"), "OK");
    assert_eq!((managed(&p), p.sent(CALL_RELEASE).len()), (vec![[4, 0xff], [3, 0]], 1));
    for bad in ["AT+CHLD=3", "AT+CHLD=4", "AT+CHLD=", "AT+CHLD=1a", "AT+CHLD=21"] {
        assert_eq!(p.at(bad), "+CME ERROR: 4", "{bad}");
    }
}

#[test]
fn a_second_call_goes_out() {
    let mut p = talking();
    assert_eq!(p.at("ATD99900000003;"), "OK");
    assert_eq!(managed(&p), [[4, 0xff]]);
    assert_eq!(p.sent(CALL_OUTGOING).len(), 2);
    let held = FIRST.replace("1,0,0,0,0", "1,0,1,0,0");
    assert_eq!(p.at("AT+CLCC"), format!("{held}|+CLCC: 2,0,2,0,0,\"99900000003\",129|OK"));
    p.modem_says(CALL_STATUS, &[0, 1, 1, 3, 0, 0]);
    // a third one there cannot be
    assert_eq!(p.at("ATD99900000004;"), "+CME ERROR: 3");
    // one that cannot be held is not disturbed
    let mut p = talking();
    p.cp.refuse.push(SS_MANAGE_CALL);
    assert_eq!(p.at("ATD99900000003;"), "+CME ERROR: 3");
    assert_eq!(p.sent(CALL_OUTGOING).len(), 1);
    assert_eq!(p.at("AT+CLCC"), format!("{FIRST}|OK"));
}

#[test]
fn a_call_ended_before_it_began() {
    let mut p = Phone::registered(Layout::J4);
    assert_eq!(p.at("ATD99900000001;"), "OK");
    // the modem is still on its way to 2G; without this ModemManager takes the call for ended
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,0,2,0,0,\"99900000001\",129|OK");
    assert_eq!(p.at("AT+CHLD=11"), "OK");
    assert_eq!(p.sent(CALL_RELEASE).len(), 1);
    assert_eq!(p.at("AT+CLCC"), "OK");
    // it had not heard that
    assert_eq!(p.modem_says(CALL_STATUS, &[0, 1, 0, 1, 0, 0]), "");
    assert_eq!(p.sent(CALL_RELEASE).len(), 2);
    assert_eq!(p.at("AT+CLCC"), "OK");
    p.modem_says(CALL_STATUS, &[0, 1, 0, 4, 0, 5]);
    // a new one is not touched by it
    assert_eq!(p.at("ATD99900000001;"), "OK");
    p.modem_says(CALL_STATUS, &[0, 1, 0, 3, 0, 0]);
    assert_eq!(p.at("AT+CLCC"), "+CLCC: 1,0,0,0,0,\"99900000001\",129|OK");
    // one the modem never speaks of again
    let mut p = Phone::registered(Layout::J4);
    p.at("ATD99900000001;");
    assert_eq!(p.later(40_000), "NO CARRIER");
    assert_eq!(p.at("AT+CLCC"), "OK");
    assert_eq!(p.m.next_timer(), None);
}

#[test]
fn emergency() {
    // made-up country: 77 is the network's
    let mut p = Phone::registered(Layout::J4);
    p.modem_says(CALL_ECC_LIST, &[0, 0, 0, 0, 0, 0, 2, 1, 2, b'7', b'7', 1, 9]);
    for (number, kind) in [("112", 7), ("77", 7), ("118", 1), ("1121", 1), ("99900000001", 1)] {
        p.at(&format!("ATD{number};"));
        assert_eq!(p.sent(CALL_OUTGOING).last().unwrap().2[1], kind, "{number}");
        p.at("AT+CHUP");
    }
    // without a network of its own the phone takes any, and more numbers count
    p.modem_says(NET_REGIST, &[0x21, 2, 7, 0, 0x34, 0x12, 0x78, 0x56, 0x34, 0x02, 0, 0xcd, 0xab]);
    p.at("ATD118;");
    assert_eq!(p.sent(CALL_OUTGOING).last().unwrap().2[1], 7);
}

fn tell(p: &mut Phone, line: &str) {
    let o = p.m.command(p.now, line);
    p.settle(o);
}

#[test]
fn emergency_without_a_sim() {
    let mut p = Phone::started(Layout::J4);
    p.modem_says(SEC_PIN_STATUS, &[0x80, 0]);
    for bad in ["emergency", "emergency 1", "emergency 1234567", "emergency 11a", "emergency +12"] {
        tell(&mut p, bad);
    }
    assert!(!p.cp.radio && p.sent(CALL_OUTGOING).is_empty());
    tell(&mut p, "emergency 112");
    // the radio comes on, and it is dialled as soon as some network is seen
    assert!(p.cp.radio);
    let first = p.sent(CALL_OUTGOING)[0].2.clone();
    assert_eq!((p.sent(CALL_OUTGOING).len(), &first[..8]), (1, &[0, 7, 0, 3, 0x21, b'1', b'1', b'2'][..]));
    p.modem_says(CALL_STATUS, &[0, 7, 0, 1, 0, 0]);
    p.modem_says(CALL_STATUS, &[0, 7, 0, 3, 0, 0]);
    p.later(60_000);
    assert_eq!(p.sent(CALL_OUTGOING).len(), 1);
    tell(&mut p, "hangup");
    assert_eq!(p.sent(CALL_RELEASE).len(), 1);
    p.modem_says(CALL_STATUS, &[0, 7, 0, 4, 0, 5]);
    assert_eq!(p.events, ["call start 1 out", "call active 1", "call end 1"]);
    p.later(5000);
    assert!(!p.cp.radio);
    p.later(REGISTRATION_HOLD);
    assert_eq!(p.m.next_timer(), None);

    // no network takes it: tried again, then the person hears so
    p.events.clear();
    p.cp.refuse.push(CALL_OUTGOING);
    tell(&mut p, "emergency 112");
    for _ in 0..20 {
        p.later(3000);
    }
    assert_eq!(p.events, ["emergency no"]);
    assert!(p.sent(CALL_OUTGOING).len() > 5 && !p.cp.radio);
    // given up by the person
    p.cp.refuse.clear();
    p.cp.mute.push(CALL_OUTGOING);
    tell(&mut p, "emergency 112");
    let tried = p.sent(CALL_OUTGOING).len();
    tell(&mut p, "hangup");
    p.later(60_000);
    assert_eq!(p.sent(CALL_OUTGOING).len(), tried);
    assert!(!p.cp.radio);
    // ModemManager switches it on meanwhile: it stays on
    p.cp.mute.clear();
    tell(&mut p, "emergency 112");
    assert_eq!(p.at("AT+CFUN=1"), "OK");
    tell(&mut p, "hangup");
    p.later(60_000);
    assert!(p.cp.radio);
}

#[test]
fn puk() {
    let mut p = Phone::with(Layout::J4);
    (p.cp.puk, p.cp.tries) = (true, 10);
    p.modem_says(PWR_PHONE_PWR_UP, &[]);
    assert_eq!(p.at("AT+CPIN?"), "+CPIN: SIM PUK|OK");
    assert_eq!(p.at("AT*EPIN?"), "*EPIN: 0,10,0,0|OK");
    // nothing that cannot be right costs a try
    for bad in ["\"1234\"", "\"1234567\",\"4321\"", "\"12345678\",\"43\"", "\"12345678\",\"432a\"", "\"12345678\""] {
        assert_eq!(p.at(&format!("AT+CPIN={bad}")), "+CME ERROR: 3", "{bad}");
    }
    assert_eq!(p.sent(SEC_PIN_STATUS).iter().filter(|s| s.1 == SET).count(), 0);
    assert_eq!(p.at("AT+CPIN=\"87654321\",\"4321\""), "+CME ERROR: 16");
    assert_eq!(p.at("AT*EPIN?"), "*EPIN: 0,9,0,0|OK"); // known before the answer went out
    assert_eq!(p.at("AT+CPIN=\"12345678\",\"4321\""), "OK");
    assert_eq!(p.at("AT+CPIN?"), "+CPIN: READY|OK");
}

#[test]
fn pin() {
    let mut p = Phone::with(Layout::J4);
    p.cp.pin = true;
    p.modem_says(PWR_PHONE_PWR_UP, &[]);
    assert_eq!(p.at("AT+CPIN?"), "+CPIN: SIM PIN|OK");
    for bad in ["AT+CPIN=\"12\"", "AT+CPIN=\"abcd\"", "AT+CPIN=\"123456789\""] {
        assert_eq!(p.at(bad), "+CME ERROR: 3");
    }
    assert_eq!(p.sent(SEC_PIN_STATUS).iter().filter(|s| s.1 == SET).count(), 0);
    assert_eq!(p.at("AT*EPIN?"), "*EPIN: 3,0,0,0|OK");
    assert_eq!(p.at("AT+CPIN=\"1111\""), "+CME ERROR: 16");
    assert_eq!(p.at("AT*EPIN?"), "*EPIN: 2,0,0,0|OK");
    // a modem that does not say how many tries are left
    p.cp.mute.push(SEC_LOCK_INFORMATION);
    assert_eq!(p.at("AT+CPIN=\"1111\""), "");
    assert_eq!(p.later(10_000), "+CME ERROR: 31");
    p.cp.mute.clear();
    // ModemManager writes a PIN as it is, also after it has chosen UCS2 for what is text
    p.at("AT+CSCS=\"UCS2\"");
    assert_eq!(p.at("AT+CPIN=\"9999\""), "+CME ERROR: 16");
    p.cp.tries = 3;
    assert_eq!(p.at("AT+CPIN=\"1234\""), "OK");
    assert_eq!(p.at("AT+CPIN?"), "+CPIN: READY|OK");
    p.at("AT+CSCS=\"IRA\"");
    // never a second time by accident
    assert_eq!(p.at("AT+CPIN=\"1234\""), "+CME ERROR: 3");
    // no card
    p.modem_says(SEC_PIN_STATUS, &[0x80, 0]);
    assert_eq!(p.at("AT+CPIN?"), "+CME ERROR: 10");
    // the card's number, in the modem's own order of digits
    p.modem_says(SEC_SIM_ICCID, &unhex("0A98100000000000000001").unwrap());
    assert_eq!(p.at("AT+CRSM=176,12258,0,0,10"), "+CRSM: 144,0,\"98100000000000000001\"|OK");
    assert_eq!(p.at("AT+CRSM=176,28589,0,0,4"), "+CME ERROR: 4");
}

#[test]
fn the_cards_lock() {
    let mut p = Phone::registered(Layout::J4);
    assert_eq!(p.at("AT+CLCK=?"), "+CLCK: (\"SC\")|OK");
    assert_eq!(p.at("AT+CLCK=\"SC\",2"), "+CLCK: 0|OK");
    assert_eq!(p.at("AT+CLCK=\"SC\",1,\"9999\""), "+CME ERROR: 16");
    assert_eq!(p.at("AT*EPIN?"), "*EPIN: 2,0,0,0|OK");
    assert_eq!(p.at("AT+CLCK=\"SC\",1,\"1234\""), "OK");
    assert_eq!(p.at("AT+CLCK=\"SC\",2"), "+CLCK: 1|OK");
    assert_eq!(p.at("AT+CPWD=\"SC\",\"1234\",\"4321\""), "OK");
    assert_eq!(p.at("AT+CPWD=\"SC\",\"1234\",\"4321\""), "+CME ERROR: 16");
    assert_eq!(p.at("AT+CLCK=\"SC\",0,\"4321\""), "OK");
    // nothing that is no PIN costs a try
    let asked = p.sent(SEC_PHONE_LOCK).len();
    assert_eq!(p.at("AT+CLCK=\"SC\",1,\"12a4\""), "+CME ERROR: 16");
    assert_eq!(p.at("AT+CLCK=\"FD\",2"), "+CME ERROR: 3");
    assert_eq!(p.sent(SEC_PHONE_LOCK).len(), asked);
    p.at("AT+CSCS=\"UCS2\"");
    assert_eq!(p.at("AT+CLCK=\"SC\",2"), "+CLCK: 0|OK");
    assert_eq!(p.at("AT+CPWD=\"SC\",\"1234\",\"4321\""), "+CME ERROR: 16");
    // a modem that does not know the question
    p.cp.mute.push(SEC_PHONE_LOCK);
    assert_eq!(p.at("AT+CLCK=\"SC\",2"), "");
    assert_eq!(p.later(2_500), "+CME ERROR: 31");
}

#[test]
fn networks_to_choose_from() {
    let mut p = Phone::registered(Layout::J4);
    assert_eq!(p.at("AT+COPS=0"), "OK");
    assert!(p.sent(NET_PLMN_SEL).is_empty(), "nobody has chosen: nothing to undo");
    assert_eq!(p.at("AT+COPS=?"), "+COPS: (2,\"Test Net\",\"\",\"00101\"),(1,\"\",\"\",\"00102\"),(3,\"\",\"\",\"001030\")|OK");
    assert_eq!(p.at("AT+COPS=1,2,\"00102\""), "OK");
    assert_eq!(p.at("AT+COPS=0"), "OK");
    assert_eq!(p.sent(NET_PLMN_SEL).last().unwrap().2[0], 2);
    assert_eq!(p.at("AT+COPS=1,2,\"00103\""), "+CME ERROR: 30");
    p.cp.refuse.push(NET_PLMN_LIST);
    p.cp.mute.push(NET_PLMN_LIST);
    assert_eq!(p.at("AT+COPS=?"), "");
    assert_eq!(p.later(170_000), "+CME ERROR: 31");
}

/// ModemManager can neither dial nor answer on its one line before the search has ended.
#[test]
fn a_call_goes_before_the_search() {
    let mut p = Phone::registered(Layout::J4);
    p.cp.refuse.push(NET_PLMN_LIST);
    p.cp.mute.push(NET_PLMN_LIST);
    assert_eq!(p.at("AT+COPS=?"), "");
    assert_eq!(p.modem_says(CALL_INCOMING, &[0, 1, 0x80, 1]), "+CME ERROR: 3|RING");
    let mut p = Phone::registered(Layout::J4);
    p.cp.refuse.push(NET_PLMN_LIST);
    p.cp.mute.push(NET_PLMN_LIST);
    assert_eq!(p.at("AT+COPS=?"), "");
    let o = p.m.command(p.now, "calling");
    assert_eq!(p.settle(o), "+CME ERROR: 3");
    assert_eq!(p.at("ATD112;"), "OK");
}

#[test]
fn codes() {
    let mut p = Phone::registered(Layout::J4);
    p.at("AT+CSCS=\"UCS2\"");
    assert_eq!(p.at("AT+CUSD=1,\"002A0031003000300023\",15"), "OK");
    let m = &p.sent(SS_USSD)[0].2;
    assert_eq!((m.len(), &m[..8]), (185, &[1, 15, 5, 0xaa, 0x18, 0x0c, 0x36, 0x02][..]));
    let text = gsm7_pack(b"1) Yes\n2) No");
    let msg = [&[2, 15, text.len() as u8][..], &text].concat();
    // the network asks back
    assert_eq!(
        p.modem_says(SS_USSD, &msg),
        "+CUSD: 1,\"003100290020005900650073000A003200290020004E006F\",15"
    );
    p.at("AT+CUSD=1,\"0031\",15");
    assert_eq!(p.sent(SS_USSD)[1].2[0], 2);
    assert_eq!(p.modem_says(SS_USSD, &[3, 15, 0]), "+CUSD: 2");
}

#[test]
fn sound_service() {
    let mut p = Phone::registered(Layout::J4);
    for l in ["route speaker", "volume 5", "mute 1", "route nowhere", "volume 300", "mute 2", "", "route"] {
        let o = p.m.command(0, l);
        p.settle(o);
    }
    assert_eq!(p.sent(SND_AUDIO_PATH_CTRL)[0].2, [6]);
    assert_eq!(p.sent(SND_SPKR_VOLUME_CTRL)[0].2, [0x11, 5]);
    assert_eq!(p.sent(SND_MIC_MUTE_CTRL)[0].2, [1]);
    assert_eq!(p.cp.seen.iter().filter(|s| s.0 >> 8 == 9).count(), 3);
}

/// Random bytes from both sides: whatever they are, it answers or ignores them,
/// and does not fall over. Overflows are checked, in the release build as well.
#[test]
fn noise() {
    let mut seed = 0x2545_f491_4f6c_dd1d_u64;
    let mut rnd = move || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed
    };
    let cmds = [
        PWR_PHONE_PWR_UP,
        PWR_PHONE_STATE,
        CALL_INCOMING,
        CALL_STATUS,
        CALL_LIST,
        CALL_ECC_LIST,
        SEC_LOCK_INFORMATION,
        SMS_SEND_MSG,
        SMS_INCOMING_MSG,
        SMS_DEVICE_READY,
        SMS_SVC_CENTER_ADDR,
        SEC_PIN_STATUS,
        SEC_SIM_ICCID,
        DISP_RSSI_INFO,
        NET_SERVING_NETWORK,
        NET_REGIST,
        NET_IDENTITY,
        MISC_ME_IMSI,
        MISC_ME_SN,
        SS_USSD,
        GPRS_IP_CONFIGURATION,
        GPRS_CALL_STATUS,
        GEN_PHONE_RES,
    ];
    let lines = [
        "AT+CFUN=1",
        "AT+CMGS=14",
        "ATD123;",
        "ATA",
        "AT+CHUP",
        "AT+CHLD=0",
        "AT+CHLD=1",
        "AT+CHLD=11",
        "AT+CHLD=2",
        "AT*EPIN?",
        "AT*ENAP=1,1",
        "AT*ENAP=0",
        "AT+CLCC",
        "AT+CREG?",
        "AT+COPS?",
        "AT+CUSD=1,\"*100#\"",
        "AT+CSCA?",
        "AT+CMGL=4",
        "AT+VTS=1",
        "AT+CSCS=\"UCS2\"",
        "AT+CMGD=1,4",
        "AT+CPIN=\"1234\"",
        "AT+CPIN=\"12345678\",\"1234\"",
        "AT*E2IPCFG?",
    ];
    let mut p = Phone::started(Layout::J4);
    for _ in 0..60_000 {
        let r = rnd();
        let len = (rnd() % 40) as usize;
        let small = r & 64 != 0;
        let bytes: Vec<u8> = (0..len).map(|_| (rnd() % if small { 8 } else { 256 }) as u8).collect();
        let now = p.now;
        let _ = match r % 7 {
            6 => p.m.command(now, ["emergency 112", "hangup", "route speaker", "emergency"][(rnd() % 4) as usize]),
            0 | 1 => {
                let cmd = cmds[(rnd() % cmds.len() as u64) as usize];
                let (aseq, kind) = ((rnd() % 256) as u8, (rnd() % 3) as u8 + 1);
                p.m.ipc(now, &build(1, aseq, cmd, kind, &bytes))
            }
            2 => p.m.ipc(now, &bytes),
            3 => p.m.at(now, &bytes),
            4 => {
                let l = lines[(rnd() % lines.len() as u64) as usize];
                p.m.at(now, format!("{l}\r").as_bytes())
            }
            _ => {
                p.now += rnd() % 3000;
                p.m.tick(p.now)
            }
        };
    }
}
