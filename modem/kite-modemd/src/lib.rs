// SPDX-License-Identifier: GPL-2.0-or-later
//! Runs a Samsung Shannon modem behind the kernel's SIPC driver.
//!
//! `Modem` is the whole conversation, as a machine without files, threads or a
//! clock of its own: messages and the time go in, messages come out. The tests
//! hold it against a modem in software. `main.rs` connects it to the devices.

// The replacements need a newer compiler than Debian 13 has.
#![allow(unknown_lints, clippy::manual_is_multiple_of, clippy::chunks_exact_to_as_chunks)]

pub mod at;
pub mod boot;
pub mod card;
pub mod config;
pub mod ipc;
pub mod log;
pub mod modem;
pub mod rfs;
pub mod sms;
pub mod store;
pub mod sys;
pub mod text;
