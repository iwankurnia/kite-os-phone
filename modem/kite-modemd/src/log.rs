// SPDX-License-Identifier: GPL-2.0-or-later
//! To stderr, which systemd puts in the journal.
//!
//! Never log an IMEI, IMSI, ICCID, a phone number, a text or a PIN.

use std::sync::atomic::{AtomicBool, Ordering};

pub static DEBUG: AtomicBool = AtomicBool::new(false);

pub fn debug_on() -> bool {
    DEBUG.load(Ordering::Relaxed)
}

#[macro_export]
macro_rules! info {
    ($($a:tt)*) => { eprintln!("{}", format_args!($($a)*)) };
}

#[macro_export]
macro_rules! debug {
    ($($a:tt)*) => { if $crate::log::debug_on() { eprintln!("<7>{}", format_args!($($a)*)) } };
}
