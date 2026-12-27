// SPDX-License-Identifier: GPL-2.0-or-later
//! kite-modemd: starts the modem, answers it, and is a modem to ModemManager.
//!
//! One thread that sleeps in poll(). It wakes up for what the modem, the phone's
//! programs or a running timer have to say, and has no timer when nothing goes
//! on: no call rings, no data connection is being made, no command waits.

use kite_modemd::boot::Image;
use kite_modemd::config::Config;
use kite_modemd::info;
use kite_modemd::modem::{Modem, Out};
use kite_modemd::rfs::Rfs;
use kite_modemd::sms::Texts;
use kite_modemd::store::{self, Source, Store};
use kite_modemd::sys::{self, PollFd, POLLIN};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{FileExt, PermissionsExt};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{Duration, Instant};

const USAGE: &str = "usage: kite-modemd [--config FILE] [--debug]
       kite-modemd [--config FILE] --import NV_DATA_BIN   copy the NV data, once
       kite-modemd [--config FILE] --check                what is there, without touching the modem";

const EVENTS: &str = "/run/kite-modem/events";
/// systemd is told not to try again after this one.
const GAVE_UP: u8 = 3;
/// A modem that has run this long was started well.
const GOOD_RUN: Duration = Duration::from_secs(300);
/// for the modem to leave the network and write its data back
const SWITCH_OFF_MS: u64 = 8_000;
const EKEYREJECTED: i32 = 129;

fn open_dev(name: &str) -> io::Result<File> {
    OpenOptions::new()
        .read(true)
        .write(true)
        .open(Path::new("/dev").join(name))
        .map_err(|e| io::Error::new(e.kind(), format!("/dev/{name}: {e}")))
}

/// Programs that want to know about calls, first of all the sound service.
/// They get a line per event and may say `route`, `volume` or `mute`; and `emergency
/// 112` and `hangup` when there is no SIM card ModemManager could call with; or `sim
/// contacts`, which ModemManager does not give out either; and `calling` before a call.
struct Events {
    listener: UnixListener,
    clients: Vec<(UnixStream, Vec<u8>)>,
}

impl Events {
    fn new(path: &str) -> io::Result<Events> {
        if let Some(dir) = Path::new(path).parent() {
            fs::create_dir_all(dir)?;
        }
        let _ = fs::remove_file(path);
        let listener = UnixListener::bind(path)?;
        fs::set_permissions(path, fs::Permissions::from_mode(0o660))?;
        listener.set_nonblocking(true)?;
        Ok(Events { listener, clients: Vec::new() })
    }

    /// It hears at once how things are.
    fn accept(&mut self, online: bool) {
        if let Ok((mut c, _)) = self.listener.accept() {
            let hello = if online { "modem online\n" } else { "modem offline\n" };
            if self.clients.len() < 8 && c.set_nonblocking(true).is_ok() && c.write_all(hello.as_bytes()).is_ok() {
                self.clients.push((c, Vec::new()));
            }
        }
    }

    /// One that does not read is dropped: nobody waits for it.
    fn tell(&mut self, line: &str) {
        self.clients.retain_mut(|(c, _)| c.write_all(format!("{line}\n").as_bytes()).is_ok());
    }

    /// Whole lines from client `i`; None: it has gone.
    fn read(&mut self, i: usize) -> Option<Vec<String>> {
        let (c, buf) = &mut self.clients[i];
        let mut b = [0; 256];
        match c.read(&mut b) {
            Ok(0) => return None,
            Ok(n) => buf.extend_from_slice(&b[..n]),
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
            Err(_) => return None,
        }
        let mut lines = Vec::new();
        while let Some(n) = buf.iter().position(|&b| b == b'\n') {
            let l: Vec<u8> = buf.drain(..=n).collect();
            lines.push(String::from_utf8_lossy(&l).trim().to_string());
        }
        (buf.len() <= 256).then_some(lines)
    }
}

enum End {
    /// we were asked to stop
    Stop,
    /// the modem did
    Gone(String),
}

struct Daemon {
    cfg: Config,
    store: Store,
    modem: Modem,
    rfs: Rfs,
    boot: File,
    ipc: File,
    files: File,
    at: Option<File>,
    events: Events,
    signals: File,
    began: Instant,
}

impl Daemon {
    fn new(cfg: Config) -> io::Result<Daemon> {
        let store = Store::open(&cfg.state)?;
        let texts = Texts::open(cfg.state.join("sms"))?;
        Ok(Daemon {
            store,
            modem: Modem::new(cfg.clone(), texts),
            rfs: Rfs::new(),
            boot: open_dev("umts_boot0")?,
            // both open before the start: the modem waits for that
            ipc: open_dev("umts_ipc0")?,
            files: open_dev("umts_rfs0")?,
            at: None,
            events: Events::new(EVENTS)?,
            signals: sys::signals()?,
            began: Instant::now(),
            cfg,
        })
    }

    fn now(&self) -> u64 {
        self.began.elapsed().as_millis() as u64
    }

    fn start_modem(&mut self) -> io::Result<()> {
        // only ever opened for reading
        let mut radio = File::open(&self.cfg.radio)
            .map_err(|e| io::Error::new(e.kind(), format!("{}: {e}", self.cfg.radio.display())))?;
        let image = Image::read(&mut radio)?;
        if u64::from(image.nv.size) > self.store.size() {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "the imported NV data is too short for this firmware"));
        }
        sys::hold(&self.boot)?;
        let boot = &self.boot;
        image.load(&mut radio, &mut self.store.reader()?, |at, b| boot.write_all_at(b, at))?;
        sys::start(&self.boot, image.boot.size, image.main.size, self.cfg.sim_slots)
    }

    fn act(&mut self, out: Vec<Out>) {
        for o in out {
            match o {
                Out::Ipc(m) => {
                    if let Err(e) = self.ipc.write_all(&m) {
                        info!("ipc: {e}");
                    }
                }
                Out::At(b) => {
                    if let Some(at) = &mut self.at {
                        if let Err(e) = write_tty(at, &b) {
                            info!("at: {e}");
                        }
                    }
                }
                Out::Event(e) => self.events.tell(&e),
                Out::NvGood => {
                    if let Err(e) = self.store.mark_good() {
                        info!("nv: cannot keep a copy: {e}");
                    }
                }
            }
        }
    }

    /// From a started modem to its end
    fn serve(&mut self) -> io::Result<End> {
        let mut stop_at: Option<u64> = None;
        let mut buf = vec![0; 8192];
        loop {
            // the port appears when there is somebody to talk to
            if self.modem.ready && self.at.is_none() && stop_at.is_none() {
                self.at = Some(open_dev("umts_at")?);
                self.events.tell("modem online");
            }
            let mut fds: Vec<PollFd> = [&self.boot, &self.ipc, &self.files, &self.signals]
                .iter()
                .map(|f| f.as_raw_fd())
                .chain([self.events.listener.as_raw_fd()])
                .chain([self.at.as_ref().map_or(-1, |f| f.as_raw_fd())])
                .chain(self.events.clients.iter().map(|c| c.0.as_raw_fd()))
                .map(|fd| PollFd { fd, events: POLLIN, revents: 0 })
                .collect();
            let next = [self.modem.next_timer(), stop_at].into_iter().flatten().min();
            sys::wait(&mut fds, next.map(|t| t.saturating_sub(self.now())))?;
            let has = |i: usize| fds[i].revents != 0;
            let now = self.now();

            if has(1) {
                let n = self.ipc.read(&mut buf)?;
                if n > 0 {
                    let out = self.modem.ipc(now, &buf[..n]);
                    self.act(out);
                }
            }
            if has(2) {
                let n = self.files.read(&mut buf)?;
                for a in self.rfs.feed(&buf[..n], &self.store) {
                    if let Err(e) = self.files.write_all(&a) {
                        info!("rfs: {e}");
                    }
                }
            }
            if has(5) {
                if let Some(at) = &mut self.at {
                    let n = at.read(&mut buf)?;
                    let out = self.modem.at(now, &buf[..n]);
                    self.act(out);
                }
            }
            // from the last: removing one does not move those before it
            for i in (6..fds.len()).rev().filter(|&i| fds[i].revents != 0) {
                match self.events.read(i - 6) {
                    Some(lines) => {
                        for l in lines {
                            let out = self.modem.command(now, &l);
                            self.act(out);
                        }
                    }
                    None => drop(self.events.clients.remove(i - 6)),
                }
            }
            if has(4) {
                self.events.accept(self.at.is_some());
            }
            let out = self.modem.tick(now);
            self.act(out);

            if has(3) && stop_at.is_none() {
                let _ = self.signals.read(&mut buf);
                info!("asked to stop: switching the modem off");
                self.at = None;
                let out = self.modem.power_off();
                self.act(out);
                stop_at = Some(now + SWITCH_OFF_MS);
            }
            // last, so that what the modem said before is not lost
            if has(0) {
                let n = self.boot.read(&mut buf)?;
                let state = String::from_utf8_lossy(&buf[..n]).trim().to_string();
                if state != "online" {
                    return Ok(if stop_at.is_some() { End::Stop } else { End::Gone(state) });
                }
            }
            if stop_at.is_some_and(|t| now >= t) {
                info!("the modem did not switch off in time");
                return Ok(End::Stop);
            }
        }
    }

    /// Wait, but not past a signal. True: go on.
    fn pause(&mut self, ms: u64) -> io::Result<bool> {
        let mut f = [PollFd { fd: self.signals.as_raw_fd(), events: POLLIN, revents: 0 }];
        sys::wait(&mut f, Some(ms))?;
        Ok(f[0].revents == 0)
    }

    fn run(&mut self) -> io::Result<ExitCode> {
        let mut failures = 0u32;
        loop {
            let since = Instant::now();
            let why = match self.start_modem() {
                Ok(()) => {
                    info!("modem started in {} ms", since.elapsed().as_millis());
                    let end = self.serve()?;
                    // ModemManager's port goes first, then the calls
                    self.at = None;
                    let now = self.now();
                    let out = self.modem.stopped(now);
                    self.act(out);
                    self.rfs.reset();
                    self.events.tell("modem offline");
                    match end {
                        End::Stop => {
                            sys::hold(&self.boot)?;
                            return Ok(ExitCode::SUCCESS);
                        }
                        End::Gone(why) => why,
                    }
                }
                // These do not get better by trying again.
                Err(e) if matches!(e.kind(), io::ErrorKind::NotFound | io::ErrorKind::InvalidData | io::ErrorKind::PermissionDenied)
                    || e.raw_os_error() == Some(EKEYREJECTED) =>
                {
                    info!("cannot start the modem: {e}");
                    return Ok(ExitCode::from(GAVE_UP));
                }
                Err(e) => format!("start: {e}"),
            };
            if since.elapsed() > GOOD_RUN {
                failures = 0;
            }
            failures += 1;
            info!("modem gone ({why}), failure {failures}");
            // The NV data the modem wrote last may be what it falls over.
            let older = match failures {
                3 => Some(Source::Good),
                4 => Some(Source::Orig),
                5 => {
                    info!("giving up; the modem stays off");
                    sys::hold(&self.boot)?;
                    return Ok(ExitCode::from(GAVE_UP));
                }
                _ => None,
            };
            if let Some(s) = older {
                if self.store.fall_back(s)? {
                    info!("nv: going back to the {s:?} copy; the last one is kept as nv.bad");
                }
            }
            if !self.pause(1000 << failures)? {
                sys::hold(&self.boot)?;
                return Ok(ExitCode::SUCCESS);
            }
        }
    }
}

/// The tty takes less than it is given when nobody reads it.
fn write_tty(at: &mut File, mut b: &[u8]) -> io::Result<()> {
    let mut tries = 0;
    while !b.is_empty() {
        match at.write(b) {
            Ok(n) => b = &b[n..],
            Err(e) if e.kind() == io::ErrorKind::WouldBlock && tries < 20 => {
                tries += 1;
                std::thread::sleep(Duration::from_millis(10));
            }
            Err(e) => return Err(e),
        }
    }
    Ok(())
}

/// Everything that can be looked at without starting anything
fn check(cfg: &Config) -> io::Result<()> {
    let mut radio = File::open(&cfg.radio)?;
    let i = Image::read(&mut radio)?;
    println!("firmware in {}:", cfg.radio.display());
    for p in [Some(&i.boot), Some(&i.main), Some(&i.nv), i.voice.as_ref()].into_iter().flatten() {
        println!("  {:5} {:9} bytes at {:#010x}, to {:#010x} of the modem's memory", p.name, p.size, p.offset, p.at);
    }
    match Store::open(&cfg.state) {
        Ok(s) if s.size() >= i.nv.size.into() => println!("NV data: {} bytes, imported", s.size()),
        Ok(s) => println!("NV data: {} bytes, the firmware wants {}", s.size(), i.nv.size),
        Err(e) => println!("NV data: {e}"),
    }
    for d in ["umts_boot0", "umts_ipc0", "umts_rfs0", "umts_at"] {
        println!("/dev/{d}: {}", if Path::new("/dev").join(d).exists() { "there" } else { "missing" });
    }
    Ok(())
}

fn main() -> ExitCode {
    let mut conf = PathBuf::from("/etc/kite/modem.conf");
    let mut import: Option<PathBuf> = None;
    let mut only_check = false;
    let mut args = std::env::args_os().skip(1);
    while let Some(a) = args.next() {
        match (a.to_str(), a.to_str().filter(|s| matches!(*s, "--config" | "--import")).and_then(|_| args.next())) {
            (Some("--config"), Some(f)) => conf = f.into(),
            (Some("--import"), Some(f)) => import = Some(f.into()),
            (Some("--check"), _) => only_check = true,
            (Some("--debug"), _) => kite_modemd::log::DEBUG.store(true, std::sync::atomic::Ordering::Relaxed),
            _ => {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            }
        }
    }
    let text = match fs::read_to_string(&conf) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(String::new()),
        r => r.map_err(|e| e.to_string()),
    };
    let cfg = match text.and_then(|t| Config::parse(&t)) {
        Ok(c) => c,
        Err(e) => {
            info!("{}: {e}", conf.display());
            return ExitCode::from(GAVE_UP);
        }
    };
    let done = if let Some(f) = import {
        fs::create_dir_all(&cfg.state)
            .and_then(|()| fs::set_permissions(&cfg.state, fs::Permissions::from_mode(0o700)))
            .and_then(|()| store::import(&cfg.state, &f))
            .map(|n| info!("imported {n} bytes into {}", cfg.state.display()))
            .map(|()| ExitCode::SUCCESS)
    } else if only_check {
        check(&cfg).map(|()| ExitCode::SUCCESS)
    } else {
        Daemon::new(cfg).and_then(|mut d| d.run())
    };
    done.unwrap_or_else(|e| {
        info!("{e}");
        // nothing imported yet, no such device: waiting does not help
        ExitCode::from(if e.kind() == io::ErrorKind::NotFound { GAVE_UP } else { 1 })
    })
}
