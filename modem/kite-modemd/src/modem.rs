// SPDX-License-Identifier: GPL-2.0-or-later
//! The conversation with the modem: what it reports, what we ask it for.
//!
//! The order of things follows two programs that are known to work with their
//! modems: samsungipcd on a Galaxy J4 (Exynos 7570: LTE data, texts, on an
//! Indonesian network) and cp-modemd.py on a Galaxy S10 (Exynos 9820: LTE data,
//! texts, USSD, calls without sound). Where they differ it says so here.

use crate::at::AtPort;
use crate::card::{Answer, Card};
use crate::config::{valid_apn, Config, Layout};
use crate::ipc::*;
use crate::sms::{valid_pdu, Texts};
use crate::text::{decode_dcs, hex};
use crate::{debug, info};
use std::collections::{BTreeMap, BTreeSet};

/// What the machine wants done
#[derive(Debug, PartialEq, Eq)]
pub enum Out {
    /// a message for /dev/umts_ipc0
    Ipc(Vec<u8>),
    /// bytes for /dev/umts_at, that is, for ModemManager
    At(Vec<u8>),
    /// a line for whoever listens on the event socket: the sound service
    Event(String),
    /// the modem has found its network with the NV data it has
    NvGood,
}

/// Why a request was sent, to know what to do with the answer
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum Why {
    Nothing,
    Power,
    Pin,
    Dial,
    CallAction,
    /// ends the only call there is
    Release(u8),
    Manage { what: Manage, again: bool },
    /// the call that goes on is held first, then this is dialled
    HoldToDial(String),
    /// an emergency call that does not come from ModemManager
    Urgent,
    LockInfo { short: bool },
    /// does the SIM card ask for its PIN
    AskLock,
    /// which networks are there, and: use this one
    Networks,
    Choose,
    Ussd,
    Sms { tpdu: Vec<u8>, retried: bool },
    DefinePdp { retried: bool },
    ActivatePdp { retried: bool },
    /// a file of the SIM card
    Card,
}

/// What can be done with several calls: the types of SS_MANAGE_CALL
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Manage {
    /// refuse the one that waits, or end those on hold (AT+CHLD=0)
    Refuse,
    /// end the active one, take the other (AT+CHLD=1)
    EndAndTake,
    /// end this one (AT+CHLD=1x)
    End(u8),
    /// hold the active one and take the other, change between two, take back (AT+CHLD=2)
    Hold,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Timer {
    /// a loss of the network that has lasted is passed on
    RegistrationLost,
    /// tell ModemManager again that it rings
    Ring,
    /// end of a dialling tone
    ToneEnd,
    /// an AT command has waited long enough
    AtTimeout,
    /// so has the network
    DataTimeout,
    /// ask which calls there are, after changing something about them
    CallCheck,
    /// the modem took a number and has not said a word about the call
    DialLost,
    /// dial for help (again)
    UrgentTry,
    /// the radio was on for a call for help only
    RadioOff,
    /// the SIM card does not answer
    CardLost,
}

pub const REGISTRATION_HOLD: u64 = 4_000;
const RING_EVERY: u64 = 5_000;
const TONE: u64 = 200;
const DATA_TIMEOUT: u64 = 60_000;
/// A call that is ended is not shown any more; if the modem still has it after this
/// time, it is.
const LEAVING: u64 = 3_000;
const DIAL_LOST: u64 = 40_000;
const CARD_LOST: u64 = 10_000;
/// After this a call for help is given up, and somebody has to find another phone.
const URGENT_FOR: u64 = 45_000;
/// 3GPP TS 22.101, 10.1.1: emergency numbers everywhere, and those that are when
/// there is no SIM card (or it is of no use here)
const URGENT: [&str; 2] = ["112", "911"];
const URGENT_WITHOUT_SIM: [&str; 6] = ["000", "08", "110", "999", "118", "119"];

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Cell {
    /// raw access technology
    pub act: u8,
    pub lac: Option<u16>,
    pub cid: Option<u32>,
    pub tac: Option<u16>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Call {
    pub incoming: bool,
    /// as in +CLCC: 0 active, 1 held, 2 dialling, 3 alerting, 4 incoming, 5 waiting
    pub stat: u8,
    pub number: String,
    /// its number at the modem
    raw: u8,
    since: u64,
    /// ended by us at that time, the modem has not confirmed it yet
    pub(crate) leaving: Option<u64>,
    /// ModemManager knows of it as a waiting call
    announced: bool,
    /// a call for help over the event socket
    urgent: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Data {
    Off,
    /// asked for, not there yet
    Wanted,
    On,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Ip {
    pub addr: [u8; 4],
    pub dns: Vec<[u8; 4]>,
}

pub struct Modem {
    pub cfg: Config,
    pub(crate) now: u64,
    pub(crate) out: Vec<Out>,
    timers: Vec<(u64, Timer)>,
    mseq: u8,
    pending: Vec<(u8, u16, Why)>,

    pub(crate) at: AtPort,

    /// it takes requests
    pub ready: bool,
    pub(crate) radio_on: bool,
    pub(crate) imei: String,
    // the SIM: raw state and lock
    pub(crate) pin: Option<(u8, u8)>,
    /// how often the PIN and the PUK may still be wrong
    pub(crate) tries: (Option<u8>, Option<u8>),
    /// ModemManager hears of a wrong one together with the new count
    pub(crate) pin_refused: bool,
    pub(crate) imsi: String,
    pub(crate) iccid: Option<[u8; 10]>,
    // the network, raw states of the two domains
    cs: u8,
    ps: u8,
    shown: (u8, u8),
    pub(crate) cell: Cell,
    pub(crate) plmn: String,
    pub(crate) operator: String,
    /// the network somebody has chosen by hand
    pub(crate) chosen: String,
    pub(crate) csq: u8,
    nv_good: bool,
    set_up: bool,
    // texts
    pub texts: Texts,
    pub(crate) smsc: Vec<u8>,
    sms_layout: Layout,
    // calls, by the number +CLCC gives them
    pub(crate) calls: BTreeMap<u8, Call>,
    /// those that have been connected once
    active: BTreeSet<u8>,
    /// taken by the modem, not among the calls yet
    pub(crate) dialled: String,
    /// ended before it was among the calls: ends as soon as it is
    dropped: bool,
    /// AT+CHUP after a failed AT+CHLD=1x would end another call
    pub(crate) keep_until: u64,
    /// emergency numbers from the SIM card and the network
    ecc: Vec<String>,
    urgent: String,
    urgent_until: u64,
    urgent_sent: bool,
    radio_borrowed: bool,
    ringing: bool,
    tone: Option<u8>,
    route: u8,
    // data
    data_layout: Layout,
    pub(crate) data: Data,
    pub(crate) ip: Option<Ip>,
    pub(crate) apn: String,
    pub(crate) auth: Option<(String, String)>,
    attached_apn: String,
    /// its contacts are being read
    card: Option<Card>,
}

/// 3GPP TS 27.007 <stat> from the modem's own. 1 to 6 are Samsung's; 7 and 10
/// turn up on LTE, where a Galaxy J4 has working data in state 7.
fn stat_3gpp(raw: u8, packet: bool) -> u8 {
    match (raw, packet) {
        (0 | 1 | 8, _) => 0,
        (2, _) | (7, true) => 1,
        (3, _) => 2,
        (4 | 9, _) => 3,
        (6, _) | (10, true) => 5,
        (7, false) => 6,
        (10, false) => 7,
        _ => 4,
    }
}

pub(crate) fn registered(stat: u8) -> bool {
    matches!(stat, 1 | 5 | 6 | 7)
}

/// 3GPP <AcT>
pub(crate) fn act_3gpp(raw: u8) -> u8 {
    match raw {
        3 => 3,
        4..=0x1f => 2,
        0x20..=0xfe => 7,
        _ => 0,
    }
}

impl Modem {
    pub fn new(cfg: Config, texts: Texts) -> Modem {
        Modem {
            now: 0,
            out: Vec::new(),
            timers: Vec::new(),
            mseq: 0x10,
            pending: Vec::new(),
            at: AtPort::new(),
            ready: false,
            radio_on: false,
            imei: String::new(),
            pin: None,
            tries: (None, None),
            pin_refused: false,
            imsi: String::new(),
            iccid: None,
            cs: 0,
            ps: 0,
            shown: (0, 0),
            cell: Cell::default(),
            plmn: String::new(),
            operator: String::new(),
            chosen: String::new(),
            csq: 99,
            nv_good: false,
            set_up: false,
            texts,
            smsc: Vec::new(),
            sms_layout: cfg.sms_layout,
            calls: BTreeMap::new(),
            active: BTreeSet::new(),
            dialled: String::new(),
            dropped: false,
            keep_until: 0,
            ecc: Vec::new(),
            urgent: String::new(),
            urgent_until: 0,
            urgent_sent: false,
            radio_borrowed: false,
            ringing: false,
            tone: None,
            route: 1,
            data_layout: cfg.data_layout,
            data: Data::Off,
            ip: None,
            apn: cfg.apn.clone(),
            auth: None,
            attached_apn: String::new(),
            card: None,
            cfg,
        }
    }

    fn take_out(&mut self) -> Vec<Out> {
        std::mem::take(&mut self.out)
    }

    /// The modem was stopped or fell over. Texts and what was learnt about its
    /// messages stay; calls are over, and whoever listens is told.
    pub fn stopped(&mut self, now: u64) -> Vec<Out> {
        self.now = now;
        self.dialled.clear();
        let ended: Vec<u8> = self.calls.keys().copied().collect();
        for n in ended {
            self.call_over(n, 0);
        }
        if !self.urgent.is_empty() {
            self.event("emergency no".into());
        }
        self.card_end(false);
        let out = self.take_out();
        let mut new = Modem::new(self.cfg.clone(), self.texts.take());
        new.sms_layout = self.sms_layout;
        new.data_layout = self.data_layout;
        new.now = now;
        *self = new;
        out
    }

    // ---- time

    pub fn next_timer(&self) -> Option<u64> {
        self.timers.iter().map(|t| t.0).min()
    }

    pub(crate) fn set_timer(&mut self, t: Timer, after: u64) {
        self.stop_timer(t);
        self.timers.push((self.now + after, t));
    }

    pub(crate) fn stop_timer(&mut self, t: Timer) {
        self.timers.retain(|x| x.1 != t);
    }

    pub fn tick(&mut self, now: u64) -> Vec<Out> {
        self.now = now;
        while let Some(i) = self.timers.iter().position(|t| t.0 <= now) {
            match self.timers.swap_remove(i).1 {
                Timer::RegistrationLost => self.show_registration(),
                Timer::Ring => self.ring(),
                Timer::ToneEnd => {
                    if let Some(t) = self.tone.take() {
                        self.send(CALL_CONT_DTMF, SET, &[2, t], Why::Nothing);
                    }
                }
                Timer::AtTimeout => self.at_timeout(),
                Timer::CallCheck => {
                    // the modem does not even answer that any more
                    let late = self.now.saturating_sub(5 * LEAVING);
                    let lost: Vec<u8> =
                        self.calls.iter().filter(|(_, c)| c.leaving.is_some_and(|t| t < late)).map(|(n, _)| *n).collect();
                    lost.into_iter().for_each(|n| self.call_over(n, 0));
                    self.send(CALL_LIST, GET, &[], Why::Nothing);
                    if self.calls.values().any(|c| c.leaving.is_some()) {
                        self.set_timer(Timer::CallCheck, LEAVING);
                    }
                }
                Timer::DialLost => {
                    info!("call: nothing came of the one that was dialled");
                    self.dialled.clear();
                    self.dropped = false;
                    if self.live() == 0 {
                        self.at_call_over(false);
                    }
                }
                Timer::UrgentTry => self.urgent_try(),
                Timer::RadioOff => {
                    if std::mem::take(&mut self.radio_borrowed) {
                        self.send(PWR_PHONE_STATE, EXEC, &[1, 0], Why::Nothing);
                    }
                }
                Timer::CardLost => self.card_end(false),
                Timer::DataTimeout => {
                    info!("data: no address from the network");
                    self.data_off();
                }
            }
        }
        self.take_out()
    }

    // ---- requests

    pub(crate) fn send(&mut self, cmd: u16, kind: u8, data: &[u8], why: Why) {
        self.mseq = if self.mseq < 0xf0 { self.mseq + 1 } else { 0x10 };
        debug!("ipc > {cmd:04x} kind {kind}, {} bytes", data.len());
        self.out.push(Out::Ipc(build(self.mseq, 0, cmd, kind, data)));
        if self.pending.len() == 64 {
            self.pending.remove(0);
        }
        self.pending.push((self.mseq, cmd, why));
    }

    fn event(&mut self, e: String) {
        self.out.push(Out::Event(e));
    }

    /// A line from the event socket: the sound service has decided on a way for
    /// the sound, or on a volume. None of it is sent unless asked for.
    pub fn command(&mut self, now: u64, line: &str) -> Vec<Out> {
        self.now = now;
        let words: Vec<&str> = line.split_ascii_whitespace().collect();
        match words[..] {
            ["route", way] => {
                let way = match way {
                    "handset" => 1,
                    "headset" => 2,
                    "bluetooth" => 4,
                    "speaker" => 6,
                    "headphone" => 7,
                    _ => return Vec::new(),
                };
                self.route = way;
                self.send(SND_AUDIO_PATH_CTRL, SET, &[way], Why::Nothing);
            }
            ["volume", v] => {
                // the type goes with the route, as the numbers in snd.h do
                let kind = match self.route {
                    6 => 0x11,
                    2 | 7 => 0x31,
                    4 => 0x41,
                    _ => 0x01,
                };
                if let Ok(v) = v.parse::<u8>() {
                    self.send(SND_SPKR_VOLUME_CTRL, SET, &[kind, v], Why::Nothing);
                }
            }
            ["mute", m @ ("0" | "1")] => {
                self.send(SND_MIC_MUTE_CTRL, SET, &[u8::from(m == "1")], Why::Nothing);
            }
            // for a phone without a usable SIM card, for which ModemManager has no calls
            ["emergency", n] if (2..=6).contains(&n.len()) && n.bytes().all(|b| b.is_ascii_digit()) => self.urgent_call(n),
            ["hangup"] => self.urgent_end(),
            ["calling"] => self.at_stop_search(),
            ["sim", "contacts"] => self.card_read(),
            _ => {}
        }
        self.take_out()
    }

    /// Ask it to leave the network, write its data back and switch off.
    pub fn power_off(&mut self) -> Vec<Out> {
        self.send(PWR_PHONE_PWR_OFF, EXEC, &[], Why::Nothing);
        self.take_out()
    }

    // ---- what the modem says

    pub fn ipc(&mut self, now: u64, bytes: &[u8]) -> Vec<Out> {
        self.now = now;
        match Msg::parse(bytes) {
            Some(m) => {
                debug!("ipc < {:04x} kind {}, {} bytes", m.cmd, m.kind, m.data.len());
                if m.cmd == GEN_PHONE_RES {
                    self.phone_res(&m);
                } else {
                    self.message(&m);
                }
            }
            None => info!("ipc: {} bytes that are no message", bytes.len()),
        }
        self.take_out()
    }

    /// {group, index, kind, code}: how a request went
    fn phone_res(&mut self, m: &Msg) {
        let (Some(&group), Some(&index), Some(code)) = (m.data.first(), m.data.get(1), u16_at(m.data, 3)) else {
            return;
        };
        let cmd = u16::from_be_bytes([group, index]);
        let at = |p: &(u8, u16, Why)| p.1 == cmd;
        let i = self
            .pending
            .iter()
            .position(|p| p.0 == m.aseq && at(p))
            .or_else(|| self.pending.iter().position(at));
        let why = i.map_or(Why::Nothing, |i| self.pending.remove(i).2);
        // samsungipcd takes the lowest bit for the failure
        let ok = code == RES_OK || (code & 1 == 0 && code & 0x8000 != 0);
        if !ok {
            info!("ipc: {cmd:04x} refused, code {code:#06x}");
        }
        self.result(why, ok);
    }

    fn message(&mut self, m: &Msg) {
        let d = m.data;
        if m.kind == RESP {
            // an answer with data in it is an answer, too
            self.pending.retain(|p| p.0 != m.aseq || p.1 != m.cmd || matches!(p.2, Why::Sms { .. }));
        }
        match m.cmd {
            PWR_PHONE_PWR_UP => self.phone_up(),
            PWR_PHONE_STATE => {
                if let Some(&s) = d.first() {
                    self.radio_on = s == 2;
                }
            }
            MISC_ME_SN => {
                // {1, length, digits}: the IMEI and a digit or two of its version
                if let (Some(1), Some(&n)) = (d.first(), d.get(1)) {
                    self.imei = digits(d.get(2..2 + usize::from(n)).unwrap_or(&[]), 15);
                }
            }
            MISC_ME_IMSI => {
                if let Some(&n) = d.first() {
                    self.imsi = digits(d.get(1..1 + usize::from(n)).unwrap_or(&[]), 15);
                }
            }
            SEC_PIN_STATUS => self.sim_state(d),
            SEC_LOCK_INFORMATION if m.kind == RESP => self.lock_info(d),
            // {lock, on}
            SEC_PHONE_LOCK if m.kind == RESP => self.at_sim_lock(d.get(1).map(|on| *on != 0)),
            NET_PLMN_LIST if m.kind == RESP => self.networks(d),
            SEC_RSIM_ACCESS if m.kind == RESP => self.card_answer(d),
            CALL_ECC_LIST => self.emergency_numbers(d),
            SEC_SIM_ICCID => {
                if let Some((&10, id)) = d.split_first() {
                    self.iccid = id.try_into().ok();
                }
            }
            NET_REGIST => self.registration(d),
            NET_SERVING_NETWORK => {
                // {?[3], plmn[6], lac, ?, cid at 12, tac at 16}
                let plmn = digits(d.get(3..9).unwrap_or(&[]), 6);
                if plmn.len() >= 5 && plmn != self.plmn {
                    if !self.plmn.is_empty() {
                        // the name was that of the old one
                        self.operator.clear();
                    }
                    self.plmn = plmn;
                }
            }
            NET_IDENTITY => {
                // the name is somewhere behind the network's number
                let printable = |b: &u8| (b' '..=b'~').contains(b);
                let letters = |w: &&[u8]| w.iter().filter(|b| b.is_ascii_alphabetic()).count() > 1;
                if let Some(n) = d.split(|b| !printable(b)).find(letters) {
                    self.operator = String::from_utf8_lossy(n).trim().replace('"', "'");
                }
            }
            DISP_RSSI_INFO => self.signal(d),
            SMS_DEVICE_READY => self.network_set_up(),
            SMS_SVC_CENTER_ADDR => {
                if let Some(&n) = d.first() {
                    if (2..=11).contains(&n) && d.len() > n.into() {
                        self.smsc = d[..=usize::from(n)].to_vec();
                    }
                }
            }
            SMS_INCOMING_MSG => self.text_arrived(d),
            SMS_SEND_MSG if m.kind == RESP => self.text_sent(d),
            CALL_INCOMING => {
                self.at_stop_search();
                // {?, type, id, line}
                if let Some(&id) = d.get(2) {
                    if let Some(c) = self.calls.get_mut(&call_number(id)) {
                        c.leaving = None; // the number of one that has gone, given out again
                    }
                    self.call_news(id, 5);
                    self.send(CALL_LIST, GET, &[], Why::Nothing);
                }
            }
            CALL_STATUS => {
                // {?, type, id, status, reason, end cause}
                if let (Some(&id), Some(&st)) = (d.get(2), d.get(3)) {
                    match st {
                        1 => self.call_news(id, 3),
                        5 => self.call_news(id, 4),
                        3 => self.call_news(id, 1),
                        4 => self.call_over(call_number(id), d.get(5).copied().unwrap_or(0)),
                        _ => {}
                    }
                    if st != 4 {
                        self.send(CALL_LIST, GET, &[], Why::Nothing);
                    }
                }
            }
            CALL_LIST if m.kind == RESP => self.call_list(d),
            SS_USSD => {
                // {state, coding, length, text}
                if let (Some(&state), Some(&dcs), Some(&n)) = (d.first(), d.get(1), d.get(2)) {
                    let text = d.get(3..3 + usize::from(n)).unwrap_or(&[]);
                    self.at_ussd(state, &decode_dcs(dcs, text));
                }
            }
            GPRS_IP_CONFIGURATION => self.address(d),
            GPRS_CALL_STATUS => {
                // {cid, status, cause}: 1 is up. A modem that is registering
                // anew reports an end, too, before there was a beginning.
                if let (Some(1), Some(&st)) = (d.first(), d.get(1)) {
                    let cause = d.get(2).copied().unwrap_or(0);
                    if st != 1 && self.data == Data::On {
                        info!("data: ended by the network, cause {cause:#04x}");
                        self.data_off();
                    } else if st != 1 && self.data == Data::Wanted {
                        info!("data: not yet, cause {cause:#04x}");
                    }
                }
            }
            _ => {}
        }
    }

    fn result(&mut self, why: Why, ok: bool) {
        match (why, ok) {
            (Why::Nothing, _) | (Why::Card, true) => {}
            (Why::Card, false) => self.card_end(false),
            (Why::Sms { tpdu, retried: false }, false) => {
                self.sms_layout = self.sms_layout.other();
                info!("sms: trying the other layout, {:?}", self.sms_layout);
                self.send_text(tpdu, true);
            }
            (Why::DefinePdp { retried }, true) => {
                if self.data == Data::Wanted {
                    let m = self.pdp_context(true);
                    self.send(GPRS_PDP_CONTEXT, SET, &m, Why::ActivatePdp { retried });
                }
            }
            (Why::ActivatePdp { .. }, true) => {}
            (Why::Release(n), true) => {
                self.leaves(n);
                self.at_result(&Why::CallAction, true);
            }
            (Why::Release(_), false) => self.at_result(&Why::CallAction, false),
            (Why::Manage { what, .. }, true) => {
                self.managed(what);
                self.at_result(&Why::CallAction, true);
            }
            // by the call's number did not work: by what it is
            (Why::Manage { what: Manage::End(n), again: false }, false) if self.calls.contains_key(&n) => {
                if matches!(self.calls[&n].stat, 1 | 5) {
                    self.manage(Manage::Refuse, true);
                } else {
                    self.send(CALL_RELEASE, EXEC, &[], Why::Release(n));
                }
            }
            (Why::Manage { .. }, false) => {
                self.keep_until = self.now + 3_000;
                self.at_result(&Why::CallAction, false);
            }
            (Why::HoldToDial(number), true) => {
                self.managed(Manage::Hold);
                self.dial(&number);
            }
            (Why::HoldToDial(_), false) => self.at_result(&Why::Dial, false),
            (Why::Dial, false) => {
                self.dialled.clear();
                self.stop_timer(Timer::DialLost);
                self.at_result(&Why::Dial, false);
            }
            (Why::Urgent, true) => self.set_timer(Timer::UrgentTry, 20_000),
            (Why::Urgent, false) => {
                self.dialled.clear();
                self.urgent_sent = false;
                self.set_timer(Timer::UrgentTry, 3_000);
            }
            (Why::LockInfo { .. }, true) => {}
            (Why::LockInfo { short: false }, false) => self.ask_tries(true),
            (Why::LockInfo { short: true }, false) => self.at_pin_refused(),
            // the answer waits for the new count
            (Why::Pin, false) => {
                self.pin_refused = true;
                self.ask_tries(false);
            }
            (Why::DefinePdp { retried } | Why::ActivatePdp { retried }, false) => {
                if self.data != Data::Wanted {
                    return;
                }
                if retried {
                    self.data_off();
                } else {
                    self.data_layout = self.data_layout.other();
                    info!("data: trying the other layout, {:?}", self.data_layout);
                    self.define_pdp(true);
                }
            }
            (why, ok) => self.at_result(&why, ok),
        }
    }

    fn phone_up(&mut self) {
        self.ready = true;
        self.send(MISC_ME_SN, GET, &[1], Why::Nothing);
        self.send(PWR_PHONE_STATE, GET, &[], Why::Nothing);
        self.send(SEC_PIN_STATUS, GET, &[], Why::Nothing);
    }

    /// Once the modem takes orders about the network. On a Galaxy J4 both the
    /// first two are needed for data: it starts for calls and texts only, and it
    /// does not complete a connection without knowing an APN for the attach.
    fn network_set_up(&mut self) {
        self.ready = true;
        if std::mem::replace(&mut self.set_up, true) {
            return;
        }
        self.send(NET_SERVICE_DOMAIN_CONFIG, SET, &[1], Why::Nothing);
        self.attach_profile();
        self.send(SMS_SVC_CENTER_ADDR, GET, &[], Why::Nothing);
        if self.imsi.is_empty() {
            self.send(MISC_ME_IMSI, GET, &[], Why::Nothing);
        }
        if self.data == Data::Wanted {
            self.define_pdp(false);
        }
    }

    // ---- SIM

    fn sim_state(&mut self, d: &[u8]) {
        let Some(&state) = d.first() else { return };
        self.pin = Some((state, d.get(1).copied().unwrap_or(0)));
        match state {
            0x01 | 0x03 => self.ask_tries(false),
            0x80 | 0x81 => {
                self.imsi.clear();
                self.iccid = None;
            }
            0x00 | 0x82 | 0x83 if self.imsi.is_empty() => {
                self.send(MISC_ME_IMSI, GET, &[], Why::Nothing);
            }
            _ => {}
        }
    }

    /// How many tries there are for the code that is wanted now. Two lengths are
    /// known: nine bytes (IPC 4.1) and libsamsung-ipc's two.
    fn ask_tries(&mut self, short: bool) {
        let mut m = vec![1, 3];
        m.resize(if short { 2 } else { 9 }, 0);
        self.send(SEC_LOCK_INFORMATION, GET, &m, Why::LockInfo { short });
    }

    fn lock_info(&mut self, d: &[u8]) {
        // {number, lock, key: 2 for the PUK, tries}
        if let (Some(3), Some(&key), Some(&n)) = (d.get(1), d.get(2), d.get(3)) {
            if key == 2 || matches!(self.pin, Some((_, 2))) {
                self.tries = (Some(0), Some(n));
            } else {
                self.tries.0 = Some(n);
            }
        }
        self.at_pin_refused();
    }

    /// "sim contact HEX" for each contact on the card, as it lies there, then "sim end";
    /// "sim no" if it cannot be read. Twice at once is once, and everybody hears it.
    fn card_read(&mut self) {
        if self.card.is_some() {
            return;
        }
        let (card, first) = Card::new();
        self.card = Some(card);
        if self.ready && self.sim() == Ok("READY") {
            self.card_ask(&first);
        } else {
            self.card_end(false);
        }
    }

    fn card_ask(&mut self, request: &[u8]) {
        self.send(SEC_RSIM_ACCESS, GET, request, Why::Card);
        self.set_timer(Timer::CardLost, CARD_LOST);
    }

    fn card_answer(&mut self, d: &[u8]) {
        let Some(card) = &mut self.card else { return };
        let (next, found) = match card.answer(d) {
            Answer::Next(request, found) => (Some(request), found),
            Answer::End(found) => (None, found),
            Answer::No => return self.card_end(false),
        };
        if let Some(contact) = found {
            self.event(format!("sim contact {}", hex(&contact)));
        }
        match next {
            Some(request) => self.card_ask(&request),
            None => self.card_end(true),
        }
    }

    fn card_end(&mut self, whole: bool) {
        if self.card.take().is_some() {
            self.stop_timer(Timer::CardLost);
            self.event(if whole { "sim end" } else { "sim no" }.into());
        }
    }

    // ---- network

    /// {count, then status, number[6], type, ?[2]}: status 2 there, 3 in use, 4 does not let us in
    fn networks(&mut self, d: &[u8]) {
        let Some((&count, rest)) = d.split_first() else { return self.at_networks(&[]) };
        let mut found: Vec<(u8, String)> = Vec::new();
        for e in rest.chunks_exact(10).take(count.into()) {
            let plmn = digits(&e[1..7], 6);
            let stat = match e[0] {
                2 => 1,
                3 => 2,
                4 => 3,
                _ => 0,
            };
            if plmn.len() >= 5 && !found.iter().any(|f| f.1 == plmn) {
                found.push((stat, plmn));
            }
        }
        self.at_networks(&found);
    }

    /// None: the SIM card's own choice
    pub(crate) fn choose_network(&mut self, plmn: Option<&str>) {
        let mut m = vec![if plmn.is_some() { 3 } else { 2 }];
        match plmn {
            Some(n) => {
                m.extend_from_slice(n.as_bytes());
                m.resize(7, b'#');
            }
            None => m.resize(7, 0),
        }
        m.push(0xff);
        self.send(NET_PLMN_SEL, SET, &m, Why::Choose);
    }

    fn registration(&mut self, d: &[u8]) {
        // {act, domain, status, edge, lac, cid, cause, tac at 11}; domain 2 is
        // calls, 3 packets, 1 both
        let (Some(&act), Some(&domain), Some(&status)) = (d.first(), d.get(1), d.get(2)) else {
            return;
        };
        if !self.urgent.is_empty() && !self.urgent_sent && !matches!(status, 0 | 1 | 3 | 8) {
            // some network is there, and any will do
            self.urgent_try();
        }
        let ps_before = registered(self.stat().1);
        if domain != 3 {
            self.cs = status;
        }
        if domain != 2 {
            self.ps = status;
        }
        let stat = self.stat();
        if registered(stat_3gpp(status, domain != 2)) {
            self.cell = Cell { act, lac: u16_at(d, 4), cid: u32_at(d, 6), tac: u16_at(d, 11) };
            if !std::mem::replace(&mut self.nv_good, true) {
                info!("registered");
                self.out.push(Out::NvGood);
                self.send(NET_SERVING_NETWORK, GET, &[], Why::Nothing);
                // in case this modem does not say when it is ready for it
                self.network_set_up();
            }
        }
        // The modem registers anew when it gets the APN for the attach. Passing
        // that on makes ModemManager give up what it is doing, so a loss has to
        // last to count.
        let lost = |new: u8, old: u8| registered(old) && !registered(new);
        if lost(stat.0, self.shown.0) || lost(stat.1, self.shown.1) {
            if !self.timers.iter().any(|t| t.1 == Timer::RegistrationLost) {
                self.set_timer(Timer::RegistrationLost, REGISTRATION_HOLD);
            }
        } else {
            self.stop_timer(Timer::RegistrationLost);
            self.show_registration();
        }
        if !ps_before && registered(stat.1) && self.data == Data::Wanted && self.set_up {
            debug!("data: packets are back, asking again");
            self.define_pdp(false);
        }
    }

    fn stat(&self) -> (u8, u8) {
        (stat_3gpp(self.cs, false), stat_3gpp(self.ps, true))
    }

    /// The states AT commands show: (calls, packets)
    pub(crate) fn shown(&self) -> (u8, u8) {
        self.shown
    }

    fn show_registration(&mut self) {
        let stat = self.stat();
        if stat == self.shown {
            return;
        }
        if !registered(stat.0) && !registered(stat.1) {
            self.csq = 99;
        }
        self.shown = stat;
        self.at_registration();
    }

    fn signal(&mut self, d: &[u8]) {
        let Some(&v) = d.first() else { return };
        if v == 0 || v > 150 {
            return;
        }
        let dbm = -i32::from(v);
        // Unasked reports of an S10 on LTE are four bytes or more and hold the
        // reference signal's power, which is some 25 dB below the total. The
        // span between Android's "poor" and "great" becomes that of AT+CSQ.
        self.csq = if d.len() >= 4 && act_3gpp(self.cell.act) == 7 {
            ((dbm + 128) * 31 / 43).clamp(0, 31) as u8
        } else {
            ((dbm + 113) / 2).clamp(0, 31) as u8
        };
    }

    // ---- texts

    fn text_arrived(&mut self, d: &[u8]) {
        // {?, type, SIM index u16, id, length, text}
        let (Some(&kind), Some(&id), Some(&n)) = (d.get(1), d.get(4), d.get(5)) else { return };
        let Some(pdu) = d.get(6..6 + usize::from(n)).filter(|p| valid_pdu(p)) else {
            info!("sms: one that makes no sense, {} bytes", d.len());
            self.report(kind, 0x8061, id);
            return;
        };
        match self.texts.add(pdu.to_vec()) {
            Ok(n) => {
                info!("sms: one arrived");
                self.report(kind, 0, id);
                self.at_text(n);
            }
            Err(e) => {
                // the network keeps it and tries again later
                info!("sms: cannot keep one: {e}");
                self.report(kind, 0x8080, id);
            }
        }
    }

    /// The type of the text goes back as it came and the last byte is 0: a
    /// Galaxy J4's modem fell over when they were not.
    fn report(&mut self, kind: u8, ack: u16, id: u8) {
        let [lo, hi] = ack.to_le_bytes();
        self.send(SMS_DELIVER_REPORT, EXEC, &[kind, lo, hi, id, 0], Why::Nothing);
    }

    /// `pdu` as in AT+CMGS, with a service centre in front, maybe an empty one
    pub(crate) fn send_text(&mut self, pdu: Vec<u8>, retried: bool) {
        let mut body = Vec::new();
        if pdu[0] == 0 && !self.smsc.is_empty() {
            body.extend_from_slice(&self.smsc);
            body.extend_from_slice(&pdu[1..]);
        } else {
            body.extend_from_slice(&pdu);
        }
        let n = body.len() as u8; // at most 12 + 164
        let mut m = match self.sms_layout {
            Layout::S10 => vec![2, 1, n],
            Layout::J4 => vec![2, 2, 0, n],
        };
        m.extend_from_slice(&body);
        self.send(SMS_SEND_MSG, EXEC, &m, Why::Sms { tpdu: pdu, retried });
    }

    fn text_sent(&mut self, d: &[u8]) {
        // {type, ack u16, reference}
        self.pending.retain(|p| !matches!(p.2, Why::Sms { .. }));
        self.at_text_sent(u16_at(d, 1) == Some(0), d.get(3).copied().unwrap_or(0));
    }

    // ---- calls

    /// Calls that are not on their way out
    pub(crate) fn live(&self) -> usize {
        self.calls.values().filter(|c| c.leaving.is_none()).count()
    }

    pub(crate) fn has_call(&self, stat: u8) -> bool {
        self.calls.values().any(|c| c.leaving.is_none() && c.stat == stat)
    }

    /// `state` as in the modem's call list: 1 active, 2 held, 3 dialling,
    /// 4 alerting, 5 incoming, 6 waiting
    fn call_news(&mut self, id: u8, state: u8) {
        let n = call_number(id);
        let mut stat = state.saturating_sub(1).min(5);
        // one that comes in while somebody talks waits, whatever its first message calls it
        if stat == 4 && self.calls.iter().any(|(m, c)| *m != n && c.leaving.is_none() && c.stat < 4) {
            stat = 5;
        }
        if self.calls.get(&n).is_some_and(|c| c.leaving.is_some()) {
            return;
        }
        if !self.calls.contains_key(&n) {
            let incoming = stat >= 4;
            let number = if incoming { String::new() } else { std::mem::take(&mut self.dialled) };
            info!("call {n}: {}", if incoming { "incoming" } else { "outgoing" });
            let urgent = !incoming && !std::mem::take(&mut self.urgent).is_empty();
            let dropped = !incoming && std::mem::take(&mut self.dropped);
            if !incoming {
                self.stop_timer(Timer::DialLost);
                self.stop_timer(Timer::UrgentTry);
            }
            let leaving = dropped.then_some(self.now);
            let call = Call { incoming, stat, number, raw: id, since: self.now, leaving, announced: false, urgent };
            self.calls.insert(n, call);
            self.event(format!("call start {n} {}", if incoming { "in" } else { "out" }));
            if dropped {
                info!("call {n}: was ended before it began");
                self.send(CALL_RELEASE, EXEC, &[], Why::Nothing);
                self.set_timer(Timer::CallCheck, 800);
                return;
            }
        }
        if let Some(c) = self.calls.get_mut(&n) {
            c.raw = id;
            // "alerting" is about the other phone
            if !(c.incoming && matches!(stat, 2 | 3)) {
                c.stat = stat;
            }
        }
        self.calls_changed();
    }

    /// Whoever listens hears once that a call is answered; ModemManager hears the
    /// ringing.
    fn calls_changed(&mut self) {
        // nothing goes on that it could wait for: it rings, or nobody could take it
        if !self.calls.values().any(|c| c.leaving.is_none() && c.stat < 4) {
            for c in self.calls.values_mut().filter(|c| c.stat == 5) {
                c.stat = 4;
            }
        }
        let new: Vec<u8> = self.calls.iter().filter(|(n, c)| c.stat == 0 && !self.active.contains(n)).map(|(n, _)| *n).collect();
        for n in new {
            self.active.insert(n);
            self.event(format!("call active {n}"));
        }
        self.ring_or_not();
    }

    fn call_over(&mut self, n: u8, cause: u8) {
        self.active.remove(&n);
        let Some(c) = self.calls.remove(&n) else { return };
        info!("call {n}: over, cause {cause}");
        let busy = c.stat != 0 && !c.incoming && cause == 17;
        if busy {
            self.event(format!("call busy {n}"));
        }
        self.event(format!("call end {n}"));
        self.calls_changed();
        // ModemManager takes "NO CARRIER" for the end of the first call it knows. With
        // another one left it finds out by itself: it asks for the list every 2 s
        // while one is held or waits.
        if self.live() == 0 && self.dialled.is_empty() {
            self.at_call_over(busy);
        }
        if !self.calls.is_empty() {
            self.set_timer(Timer::CallCheck, 800);
        } else {
            self.stop_timer(Timer::CallCheck);
            if self.radio_borrowed {
                self.set_timer(Timer::RadioOff, 5_000);
            }
        }
    }

    /// We have ended it, the modem has agreed: it is not shown any more.
    fn leaves(&mut self, n: u8) {
        if let Some(c) = self.calls.get_mut(&n) {
            c.leaving = Some(self.now);
            self.set_timer(Timer::CallCheck, LEAVING + 200);
            self.ring_or_not();
        }
    }

    /// Something about several calls. Each type is sent once: a second "hold"
    /// would undo the first.
    pub(crate) fn manage(&mut self, what: Manage, again: bool) {
        let m = self.manage_body(what);
        self.send(SS_MANAGE_CALL, SET, &m, Why::Manage { what, again });
    }

    /// {type, call, length, number[82]}; 0xff where no call is meant
    fn manage_body(&self, what: Manage) -> Vec<u8> {
        let (kind, call) = match what {
            Manage::Refuse => (1, 0xff),
            Manage::EndAndTake => (2, 0xff),
            Manage::End(n) => (3, self.calls.get(&n).map_or(0xff, |c| c.raw)),
            Manage::Hold => (4, 0xff),
        };
        let mut m = vec![kind, call];
        m.resize(85, 0);
        m
    }

    /// The modem has agreed. What it means is shown at once, as ModemManager does,
    /// and a moment later the modem is asked how it is.
    fn managed(&mut self, what: Manage) {
        let of = |calls: &BTreeMap<u8, Call>, stat: u8| -> Vec<u8> {
            calls.iter().filter(|(_, c)| c.leaving.is_none() && c.stat == stat).map(|(n, _)| *n).collect()
        };
        let (active, held, waiting) = (of(&self.calls, 0), of(&self.calls, 1), of(&self.calls, 5));
        let next = if waiting.is_empty() { &held } else { &waiting };
        let (gone, taken, put) = match what {
            Manage::Refuse => (next.clone(), vec![], vec![]),
            Manage::EndAndTake => (active, next.clone(), vec![]),
            Manage::End(n) => (vec![n], vec![], vec![]),
            Manage::Hold => (vec![], next.clone(), active),
        };
        for (list, stat) in [(taken, 0), (put, 1)] {
            for n in list {
                if let Some(c) = self.calls.get_mut(&n) {
                    c.stat = stat;
                }
            }
        }
        for n in gone {
            self.leaves(n);
        }
        self.set_timer(Timer::CallCheck, 800);
        self.calls_changed();
    }

    /// AT+CHUP and ATH. With several calls: the one that has just begun to wait
    /// (ModemManager says so when it does not know its number yet), else the active one.
    pub(crate) fn call_to_end(&self) -> Option<u8> {
        let one = |stat: &[u8]| {
            self.calls.iter().rev().find(|(_, c)| c.leaving.is_none() && stat.contains(&c.stat)).map(|(n, c)| (*n, c.since))
        };
        one(&[5]).filter(|(_, since)| self.now < since + 5_000).or_else(|| one(&[0, 2, 3])).or_else(|| one(&[0, 1, 2, 3, 4, 5])).map(|c| c.0)
    }

    /// False: there is no such call (any more).
    pub(crate) fn end_call(&mut self, n: u8) -> bool {
        let Some(stat) = self.calls.get(&n).filter(|c| c.leaving.is_none()).map(|c| c.stat) else { return false };
        if self.live() == 1 {
            self.send(CALL_RELEASE, EXEC, &[], Why::Release(n));
        } else if stat == 5 {
            self.manage(Manage::Refuse, false);
        } else {
            self.manage(Manage::End(n), false);
        }
        true
    }

    /// The number AT+CLCC gives a call that is only dialled yet
    pub(crate) fn dialled_index(&self) -> Option<u8> {
        (1..=9).find(|n| !self.calls.contains_key(n)).filter(|_| !self.dialled.is_empty())
    }

    /// The modem has taken the number but says nothing of a call yet: on the way from
    /// LTE to 2G that can last.
    pub(crate) fn drop_dialled(&mut self) -> bool {
        if self.dialled.is_empty() {
            return false;
        }
        self.dialled.clear();
        self.dropped = true;
        self.send(CALL_RELEASE, EXEC, &[], Why::Nothing);
        true
    }

    fn call_list(&mut self, d: &[u8]) {
        let Some((&count, mut rest)) = d.split_first() else { return };
        let mut seen = Vec::new();
        for i in 0..count {
            // {?, type, id, direction, status, conference, length, ?, number}
            let Some(e) = rest.get(..8) else { break };
            let len = usize::from(e[6]);
            let Some(number) = rest.get(8..8 + len) else { break };
            let (id, state) = (e[2], e[4]);
            if (1..=6).contains(&state) {
                let late = self.now.saturating_sub(LEAVING);
                if let Some(c) = self.calls.get_mut(&call_number(id)).filter(|c| c.leaving.is_some_and(|t| t <= late)) {
                    info!("call {}: does not end", call_number(id));
                    c.leaving = None;
                }
                self.call_news(id, state);
                seen.push(call_number(id));
                let mut now_known = false;
                if let Some(c) = self.calls.get_mut(&call_number(id)).filter(|c| c.number.is_empty()) {
                    c.number = dialable(number);
                    now_known = !c.number.is_empty() && c.stat == 4;
                }
                if now_known {
                    self.ring();
                }
                self.announce(call_number(id));
            }
            rest = &rest[8 + len..];
            // A Galaxy S10 has two strings and three bytes behind each entry.
            // With one call it does not matter who is right.
            if i + 1 < count && !rest.get(..8).is_some_and(looks_like_call) {
                let skip = |r: &[u8]| -> Option<usize> {
                    let a = 2 + usize::from(*r.first()?);
                    let b = 2 + usize::from(*r.get(a)?);
                    Some(a + b + 3)
                };
                let Some(r) = skip(rest).and_then(|s| rest.get(s..)) else { break };
                rest = r;
            }
        }
        if seen.len() == usize::from(count) {
            let gone: Vec<u8> = self.calls.keys().copied().filter(|n| !seen.contains(n)).collect();
            for n in gone {
                self.call_over(n, 0);
            }
        }
    }

    /// A second caller. Its number belongs to it from the first: ModemManager does not
    /// take it later. And only once.
    fn announce(&mut self, n: u8) {
        if let Some(c) = self.calls.get_mut(&n).filter(|c| c.stat == 5 && c.leaving.is_none() && !c.announced) {
            c.announced = true;
            let number = c.number.clone();
            self.at_waiting(&number);
        }
    }

    /// One that has waited is known: ModemManager finds in the list that it rings
    /// now. "RING" would be a third call to it.
    fn rings(&self) -> Option<&Call> {
        self.calls.values().find(|c| c.stat == 4 && c.leaving.is_none() && !c.announced)
    }

    fn ring_or_not(&mut self) {
        let rings = self.rings().is_some();
        if rings && !self.ringing {
            self.ringing = true;
            self.ring();
        } else if !rings {
            self.ringing = false;
            self.stop_timer(Timer::Ring);
        }
    }

    fn ring(&mut self) {
        let Some(number) = self.rings().map(|c| c.number.clone()) else {
            return;
        };
        self.at_ring(&number);
        self.set_timer(Timer::Ring, RING_EVERY);
    }

    /// The SIM card's and the network's emergency numbers
    fn emergency_numbers(&mut self, d: &[u8]) {
        // {?[6], count, then category, length, number}
        let Some(&count) = d.get(6) else { return };
        let (mut rest, mut all) = (&d[7..], Vec::new());
        for _ in 0..count.min(32) {
            let Some(&len) = rest.get(1) else { break };
            let Some(number) = rest.get(2..2 + usize::from(len)) else { break };
            let n = digits(number, 6);
            if n.len() >= 2 {
                all.push(n);
            }
            rest = &rest[2 + usize::from(len)..];
        }
        self.ecc = all;
    }

    fn is_urgent(&self, number: &str) -> bool {
        let on_network = matches!(self.stat().0, 1 | 5);
        URGENT.contains(&number) || self.ecc.iter().any(|n| n == number) || !on_network && URGENT_WITHOUT_SIM.contains(&number)
    }

    pub(crate) fn dial(&mut self, number: &str) {
        let urgent = self.is_urgent(number);
        self.dial_as(number, urgent, Why::Dial);
        self.set_timer(Timer::DialLost, DIAL_LOST);
    }

    /// The layout is that of the S10; the J4's is one byte shorter and has 0
    /// for a number without "+". Type 7 is an emergency call: any network takes it.
    fn dial_as(&mut self, number: &str, urgent: bool, why: Why) {
        self.dialled = number.to_string();
        self.dropped = false;
        let n = number.as_bytes();
        let prefix = if n[0] == b'+' { 0x11 } else { 0x21 };
        let mut m = vec![0, if urgent { 7 } else { 1 }, 0, n.len() as u8, prefix];
        m.extend(field(n, 87));
        self.send(CALL_OUTGOING, EXEC, &m, why);
    }

    pub(crate) fn hold_to_dial(&mut self, number: String) {
        let m = self.manage_body(Manage::Hold);
        self.send(SS_MANAGE_CALL, SET, &m, Why::HoldToDial(number));
    }

    /// ModemManager decides about the radio from now on.
    pub(crate) fn radio_wanted(&mut self) {
        self.radio_borrowed = false;
        self.stop_timer(Timer::RadioOff);
    }

    // ---- calls for help without ModemManager: it has no calls for a modem whose
    // SIM card is missing or locked, and leaves its radio off

    fn urgent_call(&mut self, number: &str) {
        if !self.ready || !self.calls.is_empty() || !self.dialled.is_empty() {
            self.event("emergency no".into());
            return;
        }
        self.urgent = number.to_string();
        self.urgent_until = self.now + URGENT_FOR;
        self.urgent_sent = false;
        self.stop_timer(Timer::RadioOff);
        if self.radio_on {
            self.urgent_try();
        } else {
            self.radio_borrowed = true;
            self.send(PWR_PHONE_STATE, EXEC, &[2, 2], Why::Nothing);
            // it is tried as soon as a network is seen, and without one too
            self.set_timer(Timer::UrgentTry, 6_000);
        }
    }

    fn urgent_try(&mut self) {
        if self.urgent.is_empty() {
            return;
        }
        if self.now >= self.urgent_until {
            self.urgent.clear();
            self.drop_dialled();
            self.event("emergency no".into());
            self.set_timer(Timer::RadioOff, 5_000);
            return;
        }
        self.urgent_sent = true;
        let number = self.urgent.clone();
        self.set_timer(Timer::UrgentTry, 20_000);
        self.dial_as(&number, true, Why::Urgent);
    }

    fn urgent_end(&mut self) {
        if !std::mem::take(&mut self.urgent).is_empty() {
            self.stop_timer(Timer::UrgentTry);
            self.drop_dialled();
            self.set_timer(Timer::RadioOff, 5_000);
        } else if self.calls.values().any(|c| c.urgent) {
            self.send(CALL_RELEASE, EXEC, &[], Why::Nothing);
        }
    }

    pub(crate) fn send_tone(&mut self, key: u8) {
        if let Some(t) = self.tone.replace(key) {
            self.send(CALL_CONT_DTMF, SET, &[2, t], Why::Nothing);
        }
        self.send(CALL_CONT_DTMF, SET, &[1, key], Why::Nothing);
        self.set_timer(Timer::ToneEnd, TONE);
    }

    // ---- data

    fn attach_profile(&mut self) {
        if self.apn.is_empty() || self.apn == self.attached_apn {
            return;
        }
        // struct ipc_gprs_lte_attach_apn_info_data, 194 bytes; protocol 2: IPv4
        let mut m = vec![1, 1, 2];
        m.extend(field(self.apn.as_bytes(), 101));
        m.extend([0; 23]);
        let (user, pass) = self.auth.clone().unwrap_or_default();
        m.extend(field(user.as_bytes(), 32));
        m.extend(field(pass.as_bytes(), 32));
        m.extend([0, 2, 0]);
        self.send(GPRS_LTE_ATTACH_APN_INFO, SET, &m, Why::Nothing);
        self.attached_apn = self.apn.clone();
    }

    fn define_pdp(&mut self, retried: bool) {
        let mut m = vec![1, 1, 2];
        m.extend(field(self.apn.as_bytes(), if self.data_layout == Layout::J4 { 124 } else { 139 }));
        self.send(GPRS_DEFINE_PDP_CONTEXT, SET, &m, Why::DefinePdp { retried });
    }

    fn pdp_context(&self, on: bool) -> Vec<u8> {
        let mut m = vec![u8::from(on), 1, 0, 0, 0, 0];
        let (user, pass) = self.auth.clone().unwrap_or_default();
        match self.data_layout {
            Layout::J4 => {
                m.extend(field(user.as_bytes(), 32));
                m.extend(field(pass.as_bytes(), 32));
                m.extend([0; 33]);
                if on {
                    m[4] = 0x13;
                    m[102] = 1;
                }
            }
            // where the S10 wants a password has not been worked out
            Layout::S10 => m.extend([0; 241]),
        }
        m
    }

    /// Context 1 is rmnet0; there is no other.
    pub(crate) fn data_on(&mut self) {
        self.data = Data::Wanted;
        self.ip = None;
        self.set_timer(Timer::DataTimeout, DATA_TIMEOUT);
        if self.set_up {
            self.attach_profile();
            self.define_pdp(false);
        }
    }

    pub(crate) fn data_off(&mut self) {
        self.stop_timer(Timer::DataTimeout);
        if self.data == Data::Off {
            return;
        }
        self.data = Data::Off;
        self.ip = None;
        let m = self.pdp_context(false);
        self.send(GPRS_PDP_CONTEXT, SET, &m, Why::Nothing);
        self.at_data(false);
    }

    fn address(&mut self, d: &[u8]) {
        // {cid, fields, cause, address, dns1, dns2, ...}
        if d.first() != Some(&1) || self.data == Data::Off {
            return;
        }
        let v4 = |at: usize| -> Option<[u8; 4]> {
            <[u8; 4]>::try_from(d.get(at..at + 4)?).ok().filter(|a| *a != [0; 4])
        };
        let Some(addr) = v4(3) else {
            info!("data: an answer without an address, cause {:#04x}", d.get(2).copied().unwrap_or(0));
            self.data_off();
            return;
        };
        let new = Some(Ip { addr, dns: [v4(7), v4(11)].into_iter().flatten().collect() });
        self.stop_timer(Timer::DataTimeout);
        let same = self.data == Data::On && self.ip == new;
        self.data = Data::On;
        self.ip = new;
        if !same {
            info!("data: up");
            self.at_data(true);
        }
    }

    pub(crate) fn set_apn(&mut self, apn: &str) -> bool {
        let ok = valid_apn(apn);
        if ok {
            self.apn = apn.to_string();
        }
        ok
    }
}

/// The modem numbers calls from 0 and marks incoming ones in the top bit.
fn call_number(id: u8) -> u8 {
    (id & 0x7f).saturating_add(1)
}

fn looks_like_call(e: &[u8]) -> bool {
    matches!(e[1], 1 | 3) && matches!(e[3], 1 | 2) && (1..=6).contains(&e[4]) && e[6] <= 86
}

fn digits(b: &[u8], max: usize) -> String {
    b.iter().filter(|c| c.is_ascii_digit()).take(max).map(|&c| c as char).collect()
}

fn dialable(b: &[u8]) -> String {
    b.iter().filter(|c| c.is_ascii_digit() || b"+*#".contains(c)).map(|&c| c as char).collect()
}
