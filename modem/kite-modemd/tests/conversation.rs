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
            (CALL_OUTGOING, EXEC) => d.len() == 92,
            (SMS_DELIVER_REPORT, EXEC) => d.len() == 5 && d[4] == 0,
            (SEC_PIN_STATUS, SET) => d.len() == 19 && d.starts_with(&[3, 4, 0, b'1', b'2', b'3', b'4', 0]),
            _ => true,
        };
        let mut out = vec![];
        if m.kind != GET {
            let code = if fits { RES_OK } else { 0x8001 };
            let [group, index] = m.cmd.to_be_bytes();
            let [lo, hi] = code.to_le_bytes();
            out.push(self.say(m.mseq, GEN_PHONE_RES, RESP, &[group, index, m.kind, lo, hi]));
            if !fits {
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
                let s = if self.pin { [1, 1] } else { [0x82, 0] };
                out.push(self.say(q, m.cmd, RESP, &s));
            }
            (SEC_PIN_STATUS, SET) => {
                self.pin = false;
                out.push(self.say(0, m.cmd, NOTI, &[0x82, 0]));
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
            cp: Cp { layout, mseq: 0, radio: false, pin: false, data: false, mute: vec![], seen: vec![] },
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
        ("AT+CLCK=?", "+CME ERROR: 4"),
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
    assert_eq!(p.at("AT+CPIN=\"1234\""), "OK");
    assert_eq!(p.at("AT+CPIN?"), "+CPIN: READY|OK");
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
        "AT*E2IPCFG?",
    ];
    let mut p = Phone::started(Layout::J4);
    for _ in 0..60_000 {
        let r = rnd();
        let len = (rnd() % 40) as usize;
        let small = r & 64 != 0;
        let bytes: Vec<u8> = (0..len).map(|_| (rnd() % if small { 8 } else { 256 }) as u8).collect();
        let now = p.now;
        let _ = match r % 6 {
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
