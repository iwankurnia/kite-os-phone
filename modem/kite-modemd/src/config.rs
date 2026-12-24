// SPDX-License-Identifier: GPL-2.0-or-later
//! /etc/kite/modem.conf: `key = value` lines, `#` comments.

use std::path::PathBuf;

/// Shannon firmware differs in the length of some messages. `J4` is what works
/// on a Galaxy J4 (Exynos 7570, one generation before ours), `S10` on a Galaxy
/// S10 (Exynos 9820). If the modem refuses one, the other is tried once.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Layout {
    J4,
    S10,
}

impl Layout {
    pub fn other(self) -> Layout {
        match self {
            Layout::J4 => Layout::S10,
            Layout::S10 => Layout::J4,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Config {
    /// The partition with the modem's firmware. Only ever read.
    pub radio: PathBuf,
    /// Copies of the NV data, received texts.
    pub state: PathBuf,
    /// How many SIM slots the phone has.
    pub sim_slots: u32,
    /// APN for the attach to LTE, before anybody asks for data.
    pub apn: String,
    pub data_layout: Layout,
    pub sms_layout: Layout,
    pub model: String,
}

impl Default for Config {
    fn default() -> Self {
        Config {
            radio: "/dev/disk/by-partlabel/RADIO".into(),
            state: "/var/lib/kite-modem".into(),
            sim_slots: 2,
            apn: "internet".into(),
            data_layout: Layout::J4,
            sms_layout: Layout::S10,
            model: "Shannon 327AP".into(),
        }
    }
}

impl Config {
    pub fn parse(text: &str) -> Result<Config, String> {
        let mut c = Config::default();
        for (n, line) in text.lines().enumerate() {
            let line = line.split('#').next().unwrap_or("").trim();
            if line.is_empty() {
                continue;
            }
            let bad = |why: &str| format!("line {}: {why}", n + 1);
            let (key, value) = line.split_once('=').ok_or_else(|| bad("no '='"))?;
            let (key, value) = (key.trim(), value.trim());
            let layout = || match value {
                "j4" => Ok(Layout::J4),
                "s10" => Ok(Layout::S10),
                _ => Err(bad("j4 or s10")),
            };
            match key {
                "radio" => c.radio = value.into(),
                "state" => c.state = value.into(),
                "sim_slots" => {
                    c.sim_slots = match value {
                        "1" => 1,
                        "2" => 2,
                        _ => return Err(bad("1 or 2")),
                    }
                }
                "apn" => {
                    if !valid_apn(value) {
                        return Err(bad("not an APN"));
                    }
                    c.apn = value.into();
                }
                "data_layout" => c.data_layout = layout()?,
                "sms_layout" => c.sms_layout = layout()?,
                "model" => c.model = value.into(),
                _ => return Err(bad("unknown key")),
            }
        }
        Ok(c)
    }
}

/// What fits in the modem's messages and does no harm in an AT answer.
pub fn valid_apn(s: &str) -> bool {
    s.len() <= 99 && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"-._".contains(&b))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses() {
        let c = Config::parse("# x\nsim_slots = 1 # one\napn=xl4g\n\nsms_layout = j4\n").unwrap();
        assert_eq!((c.sim_slots, c.apn.as_str(), c.sms_layout), (1, "xl4g", Layout::J4));
        for bad in ["sim_slots = 3", "apn = a\"b", "nonsense", "x = y", "data_layout = s7"] {
            assert!(Config::parse(bad).is_err(), "{bad}");
        }
        assert_eq!(Config::parse("").unwrap().sim_slots, 2);
    }
}
