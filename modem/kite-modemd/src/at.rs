// SPDX-License-Identifier: GPL-2.0-or-later
//! The AT commands ModemManager uses, answered from what `Modem` knows.
//!
//! To ModemManager this is an Ericsson modem: its "mbm" plugin is the one that
//! takes an address for a network device from AT commands (*ENAP, *E2IPCFG)
//! instead of running PPP, and it needs no code of ours. The idea and much of
//! the list of commands are from cp-modemd.py of the Galaxy S10 modem project;
//! formats were checked against ModemManager 1.24.0.

use crate::ipc::*;
use crate::modem::{act_3gpp, registered, Data, Manage, Modem, Out, Timer, Why};
use crate::sms::CAPACITY;
use crate::text::*;
use crate::{debug, info};

/// The answer to a command waits for the modem.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Busy {
    Power,
    Pin,
    Dial,
    CallAction,
    Ussd,
    Sms,
    Lock,
    Networks,
    Choose,
}

enum Reply {
    Ok,
    /// +CME ERROR
    Err(u16),
    /// +CMS ERROR
    SmsErr(u16),
    Wait(Busy, u64),
    /// wants the text for AT+CMGS
    Prompt(usize),
}

pub struct AtPort {
    buf: Vec<u8>,
    lines: Vec<String>,
    echo: bool,
    cmee: bool,
    ucs2: bool,
    /// AT+CREG, +CGREG, +CEREG
    creg: [u8; 3],
    cops_name: bool,
    prompt: Option<usize>,
    busy: Option<Busy>,
    ussd_open: bool,
}

const CREG: [&str; 3] = ["+CREG", "+CGREG", "+CEREG"];
const LINE_MAX: usize = 4096;
const CTRL_Z: u8 = 0x1a;
const ESC: u8 = 0x1b;

const NOT_ALLOWED: u16 = 3;
const NOT_SUPPORTED: u16 = 4;
const NO_SERVICE: u16 = 30;

/// the lock of the SIM card: IPC_SEC_FACILITY_TYPE_SC
const LOCK_SC: u8 = 3;

fn is_pin(c: &str) -> bool {
    (4..=8).contains(&c.len()) && c.bytes().all(|b| b.is_ascii_digit())
}

impl AtPort {
    pub fn new() -> AtPort {
        AtPort {
            buf: Vec::new(),
            lines: Vec::new(),
            echo: false,
            cmee: true,
            ucs2: false,
            creg: [0; 3],
            cops_name: false,
            prompt: None,
            busy: None,
            ussd_open: false,
        }
    }
}

impl Default for AtPort {
    fn default() -> Self {
        AtPort::new()
    }
}

/// One line can hold several commands: "&F E0 V1 +CMEE=1".
fn split_commands(line: &str) -> Vec<&str> {
    let mut out = Vec::new();
    let mut rest = line.trim_start_matches([' ', ';']);
    while let Some(first) = rest.chars().next() {
        let end = match first {
            '+' | '*' | '^' | '$' | '#' | '%' => {
                let mut quoted = false;
                rest.find(|c: char| {
                    quoted ^= c == '"';
                    c == ';' && !quoted
                })
                .unwrap_or(rest.len())
            }
            // a number to dial goes to the end
            'D' | 'd' => rest.len(),
            _ => {
                let skip = first.len_utf8() + usize::from(first == '&' && rest.len() > 1);
                let skip = if rest.is_char_boundary(skip) { skip } else { rest.len() };
                rest[skip..].find(|c: char| !c.is_ascii_digit() && c != '=' && c != '?').map_or(rest.len(), |n| n + skip)
            }
        };
        out.push(rest[..end].trim());
        rest = rest[end..].trim_start_matches([' ', ';']);
    }
    out
}

/// "1,"a,b",3" by its commas, without the quotes
fn split_args(s: &str) -> Vec<String> {
    let mut out = vec![String::new()];
    let mut quoted = false;
    for c in s.chars() {
        match c {
            '"' => quoted = !quoted,
            ',' if !quoted => out.push(String::new()),
            ' ' if !quoted => {}
            c => {
                if let Some(last) = out.last_mut() {
                    last.push(c)
                }
            }
        }
    }
    out
}

impl Modem {
    // ---- output

    fn at_out(&mut self, s: String) {
        self.out.push(Out::At(s.into_bytes()));
    }

    /// Something nobody asked for
    fn urc(&mut self, s: &str) {
        self.at_out(format!("\r\n{s}\r\n"));
    }

    fn finish(&mut self, r: Reply) {
        let mut s = String::new();
        let lines = std::mem::take(&mut self.at.lines);
        if matches!(r, Reply::Ok) {
            lines.iter().for_each(|l| s += &format!("\r\n{l}\r\n"));
        }
        s += &match r {
            Reply::Ok => "\r\nOK\r\n".to_string(),
            Reply::Err(n) if self.at.cmee => format!("\r\n+CME ERROR: {n}\r\n"),
            Reply::SmsErr(n) if self.at.cmee => format!("\r\n+CMS ERROR: {n}\r\n"),
            Reply::Err(_) | Reply::SmsErr(_) => "\r\nERROR\r\n".to_string(),
            Reply::Prompt(n) => {
                self.at.prompt = Some(n);
                "\r\n> ".to_string()
            }
            Reply::Wait(b, ms) => {
                self.at.busy = Some(b);
                self.set_timer(Timer::AtTimeout, ms);
                return;
            }
        };
        self.at_out(s);
    }

    /// The modem has answered what a command waits for.
    fn unblock(&mut self, b: Busy, r: Reply) {
        if self.at.busy == Some(b) {
            self.at.busy = None;
            self.stop_timer(Timer::AtTimeout);
            self.finish(r);
            self.at_run();
        }
    }

    pub(crate) fn at_timeout(&mut self) {
        if let Some(b) = self.at.busy {
            info!("at: the modem did not answer ({b:?})");
            self.unblock(b, if b == Busy::Sms { Reply::SmsErr(332) } else { Reply::Err(31) });
        }
    }

    // ---- input

    /// Bytes from ModemManager
    pub fn at(&mut self, now: u64, bytes: &[u8]) -> Vec<Out> {
        self.now = now;
        self.at.buf.extend_from_slice(bytes);
        self.at_run();
        if self.at.buf.len() > LINE_MAX {
            info!("at: {} bytes without an end; dropped", self.at.buf.len());
            self.at.buf.clear();
            self.at.prompt = None;
        }
        std::mem::take(&mut self.out)
    }

    fn at_run(&mut self) {
        while self.at.busy.is_none() {
            let prompt = self.at.prompt;
            let is_end = |&b: &u8| if prompt.is_some() { b == CTRL_Z || b == ESC } else { b == b'\r' || b == b'\n' };
            let Some(end) = self.at.buf.iter().position(is_end) else { return };
            let line: Vec<u8> = self.at.buf.drain(..=end).collect();
            let text = String::from_utf8_lossy(&line[..end]).trim().to_string();
            if let Some(want) = self.at.prompt.take() {
                let r = if line[end] == ESC { Reply::Ok } else { self.cmgs(want, &text) };
                self.finish(r);
                continue;
            }
            if text.is_empty() {
                continue;
            }
            if self.at.echo {
                self.at_out(format!("{text}\r"));
            }
            let r = match text.get(..2) {
                Some(at) if at.eq_ignore_ascii_case("AT") => self.at_line(&text[2..]),
                _ => Reply::Err(NOT_ALLOWED),
            };
            self.finish(r);
        }
    }

    fn at_line(&mut self, line: &str) -> Reply {
        for c in split_commands(line) {
            match self.at_command(c) {
                Reply::Ok => {}
                other => return other,
            }
        }
        Reply::Ok
    }

    fn say(&mut self, l: String) -> Reply {
        self.at.lines.push(l);
        Reply::Ok
    }

    fn at_command(&mut self, c: &str) -> Reply {
        if !c.starts_with(['+', '*', '^', '$', '#', '%']) {
            return self.basic(c);
        }
        let (name, rest) = c.split_at(c.find(['=', '?']).unwrap_or(c.len()));
        let name = name.to_ascii_uppercase();
        let args = split_args(rest.strip_prefix('=').unwrap_or(""));
        let arg = |i: usize| args.get(i).map_or("", String::as_str);
        // no argument of a command is worth a line in the log, some are secret
        debug!("at: {name}");
        match (name.as_str(), rest) {
            // ---- who is there
            ("+CGMI" | "+GMI", "") => self.say("Samsung".into()),
            ("+CGMM" | "+GMM", "") => self.say(self.cfg.model.clone()),
            ("+CGSN" | "+GSN", "" | "=1") => match self.imei.len() {
                15 => self.say(self.imei.clone()),
                _ => Reply::Err(14),
            },
            ("+GCAP", "") => self.say("+GCAP: +CGSM".into()),
            ("+WS46", "=?") => self.say("+WS46: (12,22,28,29)".into()),
            ("+CMEE", _) => {
                self.at.cmee = arg(0) != "0";
                Reply::Ok
            }
            ("+CSCS", "=?") => self.say("+CSCS: (\"IRA\",\"GSM\",\"UCS2\")".into()),
            ("+CSCS", "?") => self.say(format!("+CSCS: \"{}\"", if self.at.ucs2 { "UCS2" } else { "GSM" })),
            ("+CSCS", _) => match arg(0) {
                s @ ("UCS2" | "GSM" | "IRA") => {
                    self.at.ucs2 = s == "UCS2";
                    Reply::Ok
                }
                _ => Reply::Err(NOT_SUPPORTED),
            },

            // ---- on and off
            ("*EMRDY", "?") => self.say("*EMRDY: 1".into()),
            ("+CFUN", "=?") => self.say("+CFUN: (0,1,4),(0)".into()),
            ("+CFUN", "?") => self.say(format!("+CFUN: {}", if self.radio_on { 1 } else { 4 })),
            ("+CFUN", _) => self.cfun(arg(0)),

            // ---- the SIM
            ("+CPIN", "?") => match self.sim() {
                Ok(s) => self.say(format!("+CPIN: {s}")),
                Err(e) => Reply::Err(e),
            },
            ("+CPIN", r) if r.starts_with('=') => self.cpin(&args),
            // PIN, PUK, PIN2, PUK2. 0 stands for what is not known: the PUK's while the PIN
            // is wanted, and the other two
            ("*EPIN", "?") => match self.tries {
                (None, None) => Reply::Err(NOT_SUPPORTED),
                (pin, puk) => self.say(format!("*EPIN: {},{},0,0", pin.unwrap_or(0), puk.unwrap_or(0))),
            },
            // the SIM card's own lock, the only one that can be asked about
            ("+CLCK", "=?") => self.say("+CLCK: (\"SC\")".into()),
            ("+CLCK", _) => self.clck(&args),
            ("+CPWD", "=?") => self.say("+CPWD: (\"SC\",8)".into()),
            ("+CPWD", _) => self.cpwd(&args),
            ("+CIMI", "") => match self.imsi.len() {
                6.. => self.say(self.imsi.clone()),
                _ => Reply::Err(14),
            },
            ("+CRSM", _) => match (arg(0), arg(1), self.iccid) {
                // EF_ICCID, the only file the modem tells of
                ("176", "12258", Some(id)) => self.say(format!("+CRSM: 144,0,\"{}\"", hex(&id))),
                _ => Reply::Err(NOT_SUPPORTED),
            },
            ("+CNUM", "") => Reply::Ok,

            // ---- the network
            ("+CREG" | "+CGREG" | "+CEREG", _) => {
                let i = CREG.iter().position(|n| *n == name).unwrap_or(0);
                match rest {
                    "=?" => self.say(format!("{name}: (0-2)")),
                    "?" => {
                        let n = self.at.creg[i];
                        self.say(format!("{name}: {n},{}", self.reg(i)))
                    }
                    _ => match arg(0).parse() {
                        Ok(n @ 0..=2) => {
                            self.at.creg[i] = n;
                            Reply::Ok
                        }
                        _ => Reply::Err(NOT_SUPPORTED),
                    },
                }
            }
            ("+COPS", "?") => {
                let (cs, ps) = self.shown();
                if !(registered(cs) || registered(ps)) || self.plmn.is_empty() {
                    return self.say("+COPS: 0".into());
                }
                let act = act_3gpp(self.cell.act);
                if self.at.cops_name && !self.operator.is_empty() {
                    self.say(format!("+COPS: 0,0,\"{}\",{act}", self.encode_at(&self.operator)))
                } else {
                    self.say(format!("+COPS: 0,2,\"{}\",{act}", self.plmn))
                }
            }
            ("+COPS", "=?") => {
                self.send(NET_PLMN_LIST, GET, &[], Why::Networks);
                Reply::Wait(Busy::Networks, 170_000)
            }
            ("+COPS", _) => match arg(0) {
                // without a word to the modem when nobody has chosen one: it registers anew then
                "0" if self.chosen.is_empty() => Reply::Ok,
                "0" => {
                    self.chosen.clear();
                    self.choose_network(None);
                    Reply::Wait(Busy::Choose, 60_000)
                }
                "1" if arg(1) == "2" => match self.decode_at(arg(2)) {
                    Some(n) if (5..=6).contains(&n.len()) && n.bytes().all(|b| b.is_ascii_digit()) => {
                        self.choose_network(Some(&n));
                        self.chosen = n;
                        Reply::Wait(Busy::Choose, 60_000)
                    }
                    _ => Reply::Err(NOT_SUPPORTED),
                },
                "3" => {
                    self.at.cops_name = arg(1) != "2";
                    Reply::Ok
                }
                _ => Reply::Err(NOT_SUPPORTED),
            },
            ("+CSQ", "") => self.say(format!("+CSQ: {},99", self.csq)),
            ("+CGATT", "?") => self.say(format!("+CGATT: {}", u8::from(registered(self.shown().1)))),
            ("+CGATT", _) => Reply::Ok,

            // ---- texts
            ("+CMGF", "=?") => self.say("+CMGF: (0)".into()),
            ("+CMGF", "?") => self.say("+CMGF: 0".into()),
            ("+CMGF", "=0") => Reply::Ok,
            ("+CSMS", "=?") => self.say("+CSMS: (0)".into()),
            ("+CSMS", "?") => self.say("+CSMS: 0,1,1,0".into()),
            ("+CSMS", _) => self.say("+CSMS: 1,1,0".into()),
            ("+CNMI", "=?") => self.say("+CNMI: (0-2),(0,1),(0),(0),(0)".into()),
            ("+CPMS", "=?") => self.say("+CPMS: (\"ME\"),(\"ME\"),(\"ME\")".into()),
            ("+CPMS", "?") => {
                let one = format!("\"ME\",{},{CAPACITY}", self.texts.all.len());
                self.say(format!("+CPMS: {one},{one},{one}"))
            }
            ("+CPMS", _) => {
                if args.iter().any(|a| a != "ME") {
                    return Reply::SmsErr(302);
                }
                let one = format!("{},{CAPACITY}", self.texts.all.len());
                self.say(format!("+CPMS: {one},{one},{one}"))
            }
            ("+CMGL", "=?") => self.say("+CMGL: (0-4)".into()),
            ("+CMGL", _) => {
                let want: u8 = arg(0).parse().unwrap_or(4);
                let list: Vec<u16> = self
                    .texts
                    .all
                    .iter()
                    .filter(|(_, t)| want == 4 || want == u8::from(t.read))
                    .map(|(n, _)| *n)
                    .collect();
                for n in list {
                    self.show_text("+CMGL", Some(n), n);
                }
                Reply::Ok
            }
            ("+CMGR", _) => match arg(0).parse() {
                Ok(n) if self.show_text("+CMGR", None, n) => Reply::Ok,
                _ => Reply::SmsErr(321),
            },
            ("+CMGD", "=?") => {
                let list: Vec<String> = self.texts.all.keys().map(u16::to_string).collect();
                self.say(format!("+CMGD: ({}),(0-4)", list.join(",")))
            }
            ("+CMGD", _) => {
                let all: Vec<(u16, bool)> = self.texts.all.iter().map(|(n, t)| (*n, t.read)).collect();
                match (arg(0).parse::<u16>(), arg(1)) {
                    (Ok(n), "" | "0") => self.texts.delete(n),
                    (_, "1" | "2" | "3") => all.iter().filter(|t| t.1).for_each(|t| self.texts.delete(t.0)),
                    (_, "4") => all.iter().for_each(|t| self.texts.delete(t.0)),
                    _ => return Reply::SmsErr(321),
                }
                Reply::Ok
            }
            ("+CMGS", _) => match arg(0).parse() {
                Ok(n @ 1..=164) => Reply::Prompt(n),
                _ => Reply::SmsErr(304),
            },
            ("+CSCA", "?") => match self.smsc.get(1) {
                Some(&kind) => {
                    let digits: String = self.smsc[2..].iter().flat_map(|b| [b & 15, b >> 4]).filter(|d| *d < 10).map(|d| char::from(b'0' + d)).collect();
                    let plus = if kind == 0x91 { "+" } else { "" };
                    self.say(format!("+CSCA: \"{}\",{kind}", self.encode_at(&format!("{plus}{digits}"))))
                }
                None => Reply::SmsErr(330),
            },

            // ---- calls
            ("+CLCC", "") => {
                let mut list: Vec<String> = self
                    .calls
                    .iter()
                    .filter(|(_, c)| c.leaving.is_none())
                    .map(|(n, c)| {
                        let kind = if c.number.starts_with('+') { 145 } else { 129 };
                        let dir = u8::from(c.incoming);
                        format!("+CLCC: {n},{dir},{},0,0,\"{}\",{kind}", c.stat, c.number)
                    })
                    .collect();
                if let Some(n) = self.dialled_index() {
                    // or ModemManager takes the call it has started for ended
                    let kind = if self.dialled.starts_with('+') { 145 } else { 129 };
                    list.push(format!("+CLCC: {n},0,2,0,0,\"{}\",{kind}", self.dialled));
                }
                self.at.lines.extend(list);
                Reply::Ok
            }
            ("+CLCC", "=?") => Reply::Ok,
            ("+CHUP", "") => self.hang_up(),
            ("+CHLD", "=?") => self.say("+CHLD: (0,1,1x,2)".into()),
            ("+CHLD", _) => self.chld(arg(0)),
            // whether the network offers call waiting is not asked, nor changed
            ("+CCWA", _) if args.len() > 1 => Reply::Err(NOT_SUPPORTED),
            ("+VTS", _) => {
                let on_air = self.calls.values().any(|c| c.stat == 0);
                match arg(0).as_bytes() {
                    [k] if on_air && b"0123456789*#ABCD".contains(k) => {
                        self.send_tone(*k);
                        Reply::Ok
                    }
                    _ => Reply::Err(NOT_ALLOWED),
                }
            }

            // ---- codes like *100#
            ("+CUSD", "=?") => self.say("+CUSD: (0-2)".into()),
            ("+CUSD", "?") => self.say("+CUSD: 1".into()),
            ("+CUSD", _) => self.cusd(arg(0), args.get(1).map(String::as_str)),

            // ---- data
            ("+CGDCONT", "=?") => self.say("+CGDCONT: (1-1),\"IP\",,,(0),(0)".into()),
            ("+CGDCONT", "?") => self.say(format!("+CGDCONT: 1,\"IP\",\"{}\",\"\",0,0", self.apn)),
            ("+CGDCONT", _) => match (arg(0), arg(1), arg(2)) {
                ("1", "", _) => Reply::Ok,
                ("1", "IP", apn) if self.set_apn(apn) => Reply::Ok,
                _ => Reply::Err(NOT_SUPPORTED),
            },
            ("*EIAAUW", _) => {
                // {context, 1, user, password}
                let (user, pass) = (self.decode_at(arg(2)), self.decode_at(arg(3)));
                match (user, pass) {
                    (Some(u), Some(p)) if u.len() < 32 && p.len() < 32 => {
                        self.auth = Some((u, p)).filter(|a| !(a.0.is_empty() && a.1.is_empty()));
                        Reply::Ok
                    }
                    _ => Reply::Err(NOT_ALLOWED),
                }
            }
            ("*ENAP", "?") => {
                let n = match self.data {
                    Data::Off => 0,
                    Data::On => 1,
                    Data::Wanted => 2,
                };
                self.say(format!("*ENAP: {n}"))
            }
            ("*ENAP", _) => match (arg(0), arg(1)) {
                ("1", "" | "1") => {
                    self.data_on();
                    Reply::Ok
                }
                ("0", _) => {
                    self.data_off();
                    Reply::Ok
                }
                _ => Reply::Err(NOT_SUPPORTED),
            },
            ("*E2IPCFG", "?") => match &self.ip {
                Some(ip) => {
                    let dot = |a: &[u8; 4]| format!("{}.{}.{}.{}", a[0], a[1], a[2], a[3]);
                    // There is no gateway on a line with two ends, but the
                    // plugin insists on one: any other address will do.
                    let [a, b, c, d] = ip.addr;
                    let mut s = format!("*E2IPCFG: (1,\"{}\")(2,\"{}\")", dot(&ip.addr), dot(&[a, b, c, d ^ 1]));
                    ip.dns.iter().for_each(|x| s += &format!("(3,\"{}\")", dot(x)));
                    self.say(s)
                }
                None => Reply::Err(NOT_ALLOWED),
            },

            // ---- settings that are what they are
            (
                "+CNMI" | "+CSCA" | "+CLIP" | "+CRC" | "+CCWA" | "+CVHU" | "+CR" | "+CGSMS" | "+CMMS" | "*ERINFO"
                | "*E2NAP" | "*EPEE" | "*EIAD" | "*E2RESET" | "+IFC",
                r,
            ) if !r.ends_with('?') => Reply::Ok,
            _ => Reply::Err(NOT_SUPPORTED),
        }
    }

    fn basic(&mut self, c: &str) -> Reply {
        let first = c.chars().next().unwrap_or(' ').to_ascii_uppercase();
        match first {
            'E' => {
                self.at.echo = c.ends_with('1');
                Reply::Ok
            }
            'I' => self.say(format!("Samsung {}", self.cfg.model)),
            'D' => {
                let n: String = c[1..].trim_end_matches(';').chars().filter(|c| !" -".contains(*c)).collect();
                let ok = (1..=40).contains(&n.len())
                    && n.char_indices().all(|(i, c)| c.is_ascii_digit() || "*#".contains(c) || (c == '+' && i == 0));
                if !ok || n == "+" {
                    return Reply::Err(NOT_ALLOWED);
                }
                if !self.dialled.is_empty() || self.has_call(2) || self.has_call(3) || (self.has_call(0) && self.has_call(1)) {
                    return Reply::Err(NOT_ALLOWED);
                }
                if self.has_call(0) {
                    self.hold_to_dial(n);
                } else {
                    self.dial(&n);
                }
                Reply::Wait(Busy::Dial, 20_000)
            }
            'A' => {
                if !self.has_call(4) {
                    return Reply::Err(NOT_ALLOWED);
                }
                self.send(CALL_ANSWER, EXEC, &[], Why::CallAction);
                Reply::Wait(Busy::CallAction, 10_000)
            }
            'H' => self.hang_up(),
            _ => Reply::Ok, // Z, &F, V1, Q0, X4, &C1, S0=0
        }
    }

    fn cfun(&mut self, mode: &str) -> Reply {
        let on = match mode {
            "1" => true,
            "0" | "4" => false,
            _ => return Reply::Err(NOT_SUPPORTED),
        };
        self.radio_wanted();
        if on == self.radio_on {
            return Reply::Ok;
        }
        if !on {
            self.data_off();
        }
        self.send(PWR_PHONE_STATE, EXEC, if on { &[2, 2] } else { &[1, 0] }, Why::Power);
        Reply::Wait(Busy::Power, 20_000)
    }

    /// What +CPIN? says
    pub(crate) fn sim(&self) -> Result<&'static str, u16> {
        match self.pin {
            Some((0x00 | 0x04 | 0x82 | 0x83, _)) => Ok("READY"),
            Some((0x01 | 0x03, 2)) => Ok("SIM PUK"),
            Some((0x01 | 0x03, 5)) => Err(13),
            Some((0x01 | 0x03, _)) => Ok("SIM PIN"),
            Some((0x05, _)) => Ok("PH-NET PIN"),
            Some((0x06, _)) => Ok("PH-NETSUB PIN"),
            Some((0x07, _)) => Ok("PH-SP PIN"),
            Some((0x08, _)) => Ok("PH-CORP PIN"),
            Some((0x80, _)) => Err(10),
            Some((0x02 | 0x81, _)) => Err(13),
            _ => Err(14),
        }
    }

    /// Only what is wanted, and never twice: each wrong one counts, and after ten
    /// wrong PUKs the card is of no use to anybody.
    fn cpin(&mut self, args: &[String]) -> Reply {
        let codes: Vec<String> = args.iter().map(|a| self.code_at(a).unwrap_or_default()).collect();
        let good = |c: &String, least: usize| (least..=8).contains(&c.len()) && c.bytes().all(|b| b.is_ascii_digit());
        // {type, lengths, two fields}: struct ipc_sec_pin_status_request_data. The new PIN
        // comes first, the PUK second: Replicant's samsung-ril (sim.c), oFono's
        // samsungipcmodem (sim.c) and the first samsung-ril (sec.c) agree on that.
        let (first, second) = match (&codes[..], self.sim()) {
            ([pin], Ok("SIM PIN")) if good(pin, 4) => (pin.as_str(), ""),
            ([puk, pin], Ok("SIM PUK")) if good(puk, 8) && good(pin, 4) => (pin.as_str(), puk.as_str()),
            ([_] | [_, _], _) => return Reply::Err(NOT_ALLOWED),
            _ => return Reply::Err(NOT_SUPPORTED),
        };
        let mut m = vec![3, first.len() as u8, second.len() as u8];
        m.extend_from_slice(first.as_bytes());
        m.resize(3 + 8, 0);
        m.extend_from_slice(second.as_bytes());
        m.resize(3 + 16, 0);
        self.send(SEC_PIN_STATUS, SET, &m, Why::Pin);
        Reply::Wait(Busy::Pin, 10_000)
    }

    /// 3GPP TS 27.007, 7.4: {what, 0 off, 1 on, 2 how is it, the PIN}
    fn clck(&mut self, args: &[String]) -> Reply {
        let arg = |i: usize| args.get(i).map_or("", String::as_str);
        if self.code_at(arg(0)).as_deref() != Some("SC") || self.sim() != Ok("READY") {
            return Reply::Err(NOT_ALLOWED);
        }
        let on = match arg(1) {
            "2" => {
                self.send(SEC_PHONE_LOCK, GET, &[LOCK_SC], Why::AskLock);
                return Reply::Wait(Busy::Lock, 2_500); // ModemManager waits for three seconds
            }
            "0" => 0,
            "1" => 1,
            _ => return Reply::Err(NOT_SUPPORTED),
        };
        let Some(pin) = self.code_at(arg(2)).filter(|p| is_pin(p)) else { return Reply::Err(16) };
        // {lock, on, length, PIN[39]}
        let mut m = vec![LOCK_SC, on, pin.len() as u8];
        m.extend(field(pin.as_bytes(), 39));
        self.send(SEC_PHONE_LOCK, SET, &m, Why::Pin);
        Reply::Wait(Busy::Pin, 10_000)
    }

    fn cpwd(&mut self, args: &[String]) -> Reply {
        let codes: Vec<String> = args.iter().map(|a| self.code_at(a).unwrap_or_default()).collect();
        match &codes[..] {
            [what, old, new] if what == "SC" && is_pin(old) && is_pin(new) && self.sim() == Ok("READY") => {
                // {lock, lengths, the old PIN[39], the new one[39]}
                let mut m = vec![LOCK_SC, old.len() as u8, new.len() as u8];
                m.extend(field(old.as_bytes(), 39));
                m.extend(field(new.as_bytes(), 39));
                self.send(SEC_CHANGE_LOCKING_PW, SET, &m, Why::Pin);
                Reply::Wait(Busy::Pin, 10_000)
            }
            _ => Reply::Err(NOT_ALLOWED),
        }
    }

    pub(crate) fn at_sim_lock(&mut self, on: Option<bool>) {
        if self.at.busy != Some(Busy::Lock) {
            return;
        }
        let r = match on {
            Some(on) => self.say(format!("+CLCK: {}", u8::from(on))),
            None => Reply::Err(NOT_SUPPORTED),
        };
        self.unblock(Busy::Lock, r);
    }

    /// A call matters more than the list of networks: ModemManager has one line, and says neither "dial" nor "answer" on it
    /// before the search has its answer, which may take minutes.
    pub(crate) fn at_stop_search(&mut self) {
        self.unblock(Busy::Networks, Reply::Err(NOT_ALLOWED));
    }

    /// (3GPP's state, number) of each network
    pub(crate) fn at_networks(&mut self, found: &[(u8, String)]) {
        if self.at.busy != Some(Busy::Networks) {
            return;
        }
        let list: Vec<String> = found
            .iter()
            .map(|(stat, plmn)| {
                let name = if *plmn == self.plmn { self.encode_at(&self.operator) } else { String::new() };
                format!("({stat},\"{name}\",\"\",\"{plmn}\")")
            })
            .collect();
        self.at.lines.push(format!("+COPS: {}", list.join(",")));
        self.unblock(Busy::Networks, Reply::Ok);
    }

    /// A code was wrong; what is known of the tries is new.
    pub(crate) fn at_pin_refused(&mut self) {
        if std::mem::take(&mut self.pin_refused) {
            self.unblock(Busy::Pin, Reply::Err(16));
        }
    }

    fn hang_up(&mut self) -> Reply {
        // ModemManager falls back to this when AT+CHLD=1x failed; it would hit the other call
        if self.live() > 1 && self.now < self.keep_until {
            return Reply::Err(NOT_ALLOWED);
        }
        match self.call_to_end() {
            Some(n) => {
                self.end_call(n);
                Reply::Wait(Busy::CallAction, 10_000)
            }
            None => {
                self.drop_dialled();
                Reply::Ok
            }
        }
    }

    /// 3GPP TS 27.007, 7.13: several calls. Conferences (3) and handing over (4) are
    /// not offered.
    fn chld(&mut self, what: &str) -> Reply {
        let other = self.has_call(1) || self.has_call(5);
        match what {
            "0" if other => self.manage(Manage::Refuse, false),
            "1" if other => self.manage(Manage::EndAndTake, false),
            "2" if other || self.has_call(0) => self.manage(Manage::Hold, false),
            "0" | "1" | "2" => return Reply::Err(NOT_ALLOWED),
            _ => match what.strip_prefix('1').and_then(|n| n.parse().ok()) {
                // over already: an error would have ModemManager end another one instead
                Some(n) => {
                    if !self.end_call(n) {
                        if self.dialled_index() == Some(n) {
                            self.drop_dialled();
                        }
                        return Reply::Ok;
                    }
                }
                None => return Reply::Err(NOT_SUPPORTED),
            },
        }
        Reply::Wait(Busy::CallAction, 10_000)
    }

    /// {number, state} of +CREG and its like, without the leading n
    fn reg(&self, i: usize) -> String {
        let (cs, ps) = self.shown();
        let act = act_3gpp(self.cell.act);
        let stat = match i {
            0 => cs,
            2 if registered(ps) && act != 7 => 0,
            _ => ps,
        };
        let area = if act == 7 { self.cell.tac.filter(|t| *t != 0).or(self.cell.lac) } else { self.cell.lac };
        match (self.at.creg[i], area, self.cell.cid) {
            (2, Some(area), Some(cid)) if registered(stat) => format!("{stat},\"{area:04X}\",\"{cid:08X}\",{act}"),
            _ => stat.to_string(),
        }
    }

    fn show_text(&mut self, cmd: &str, listed: Option<u16>, n: u16) -> bool {
        let Some(t) = self.texts.all.get(&n) else { return false };
        let index = listed.map_or(String::new(), |n| format!("{n},"));
        let line = format!("{cmd}: {index}{},,{}\r\n{}", u8::from(t.read), t.tpdu_len(), hex(&t.pdu));
        self.at.lines.push(line);
        self.texts.mark_read(n);
        true
    }

    fn cmgs(&mut self, want: usize, text: &str) -> Reply {
        let Some(pdu) = unhex(text) else { return Reply::SmsErr(304) };
        let ok = pdu.first().is_some_and(|&n| n <= 11 && pdu.len() == 1 + usize::from(n) + want);
        if !ok {
            return Reply::SmsErr(304);
        }
        self.send_text(pdu, false);
        // the network may take its time
        Reply::Wait(Busy::Sms, 60_000)
    }

    fn cusd(&mut self, mode: &str, text: Option<&str>) -> Reply {
        if mode == "2" {
            self.at.ussd_open = false;
            return Reply::Ok;
        }
        let Some(text) = text else { return Reply::Ok };
        let Some(packed) = self.decode_at(text).filter(|t| (1..=182).contains(&t.len())).and_then(|t| string_to_gsm7(&t)) else {
            return Reply::Err(NOT_ALLOWED);
        };
        let packed = gsm7_pack(&packed);
        let mut m = vec![if self.at.ussd_open { 2 } else { 1 }, 0x0f, packed.len() as u8];
        m.extend_from_slice(&packed);
        m.resize(185, 0);
        self.send(SS_USSD, EXEC, &m, Why::Ussd);
        Reply::Wait(Busy::Ussd, 20_000)
    }

    /// A text in the character set ModemManager has chosen
    fn decode_at(&self, s: &str) -> Option<String> {
        if self.at.ucs2 {
            unhex(s).map(|b| ucs2_to_string(&b))
        } else {
            Some(s.to_string())
        }
    }

    /// A PIN, or what a lock is called. ModemManager writes both as they are, whatever character set it has chosen;
    /// as UCS2 the PIN 9999 would be one Chinese character.
    fn code_at(&self, s: &str) -> Option<String> {
        if s == "SC" || is_pin(s) {
            Some(s.to_string())
        } else {
            self.decode_at(s)
        }
    }

    fn encode_at(&self, s: &str) -> String {
        if self.at.ucs2 {
            hex(&string_to_ucs2(s))
        } else {
            s.replace('"', "'")
        }
    }

    // ---- news from the modem

    pub(crate) fn at_result(&mut self, why: &Why, ok: bool) {
        let r = if ok { Reply::Ok } else { Reply::Err(NOT_ALLOWED) };
        match why {
            Why::Power => self.unblock(Busy::Power, r),
            Why::Pin => self.unblock(Busy::Pin, if ok { Reply::Ok } else { Reply::Err(16) }),
            Why::Dial => self.unblock(Busy::Dial, r),
            Why::CallAction => self.unblock(Busy::CallAction, r),
            Why::Ussd => self.unblock(Busy::Ussd, if ok { Reply::Ok } else { Reply::Err(100) }),
            // taken; what was asked for comes in a message of its own
            Why::AskLock | Why::Networks if ok => {}
            Why::AskLock => self.unblock(Busy::Lock, Reply::Err(NOT_SUPPORTED)),
            Why::Networks => self.unblock(Busy::Networks, Reply::Err(NOT_SUPPORTED)),
            Why::Choose => {
                if !ok {
                    self.chosen.clear();
                }
                self.unblock(Busy::Choose, if ok { Reply::Ok } else { Reply::Err(NO_SERVICE) });
            }
            // accepted; the reference number comes in a message of its own
            Why::Sms { .. } if ok => {}
            Why::Sms { .. } => self.unblock(Busy::Sms, Reply::SmsErr(500)),
            _ => {}
        }
    }

    pub(crate) fn at_text_sent(&mut self, ok: bool, reference: u8) {
        if ok && self.at.busy == Some(Busy::Sms) {
            self.at.lines.push(format!("+CMGS: {reference}"));
        }
        self.unblock(Busy::Sms, if ok { Reply::Ok } else { Reply::SmsErr(500) });
    }

    pub(crate) fn at_registration(&mut self) {
        for (i, name) in CREG.iter().enumerate() {
            if self.at.creg[i] > 0 {
                self.urc(&format!("{name}: {}", self.reg(i)));
            }
        }
    }

    pub(crate) fn at_text(&mut self, n: u16) {
        self.urc(&format!("+CMTI: \"ME\",{n}"));
    }

    pub(crate) fn at_ring(&mut self, number: &str) {
        self.urc("RING");
        if !number.is_empty() {
            let kind = if number.starts_with('+') { 145 } else { 129 };
            self.urc(&format!("+CLIP: \"{number}\",{kind}"));
        }
    }

    /// Somebody calls while another call goes on.
    pub(crate) fn at_waiting(&mut self, number: &str) {
        let kind = if number.starts_with('+') { 145 } else { 129 };
        self.urc(&format!("+CCWA: \"{number}\",{kind},1"));
    }

    pub(crate) fn at_call_over(&mut self, was_busy: bool) {
        self.urc(if was_busy { "BUSY" } else { "NO CARRIER" });
    }

    /// state: 1 finished, 2 the network wants an answer, 3 ended, others: no
    pub(crate) fn at_ussd(&mut self, state: u8, text: &str) {
        let m = match state {
            1 => 0,
            2 => 1,
            3 => 2,
            _ => 4,
        };
        self.at.ussd_open = m == 1;
        if text.is_empty() {
            self.urc(&format!("+CUSD: {m}"));
        } else {
            // a line break would end the message for ModemManager
            let text = if self.at.ucs2 { text.to_string() } else { text.replace(['\r', '\n'], " ") };
            self.urc(&format!("+CUSD: {m},\"{}\",15", self.encode_at(&text)));
        }
    }

    pub(crate) fn at_data(&mut self, up: bool) {
        self.urc(if up { "*E2NAP: 1" } else { "*E2NAP: 0" });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lines() {
        assert_eq!(split_commands("&F E0 V1 X4 &C1 +CMEE=1"), ["&F", "E0", "V1", "X4", "&C1", "+CMEE=1"]);
        assert_eq!(split_commands("E0V1;+CREG?;+CUSD=1,\"a;b\",15"), ["E0", "V1", "+CREG?", "+CUSD=1,\"a;b\",15"]);
        assert_eq!(split_commands("D*100#;"), ["D*100#;"]);
        assert_eq!(split_commands("S0=0"), ["S0=0"]);
        assert_eq!(split_commands("&"), ["&"]);
        assert_eq!(split_commands("&é1"), ["&é1"]);
        assert!(split_commands("").is_empty());
        assert_eq!(split_args("1, \"a,b\",,3"), ["1", "a,b", "", "3"]);
    }
}
