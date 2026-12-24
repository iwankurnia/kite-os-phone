// SPDX-License-Identifier: GPL-2.0-or-later
//! The few system calls the standard library does not have. All `unsafe` code
//! of the program is in this file.

use std::fs::File;
use std::io;
use std::os::fd::{AsRawFd, FromRawFd, RawFd};

pub const POLLIN: i16 = 1;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct PollFd {
    pub fd: RawFd,
    pub events: i16,
    pub revents: i16,
}

/// struct sipc_start of the kernel driver (sipc-uapi.h)
#[repr(C)]
struct SipcStart {
    boot_size: u32,
    main_size: u32,
    sim_slots: u32,
    reserved: u32,
}

const SIPC_IOC_HOLD: u32 = 0x5370; // _IO('S', 0x70)
const SIPC_IOC_START: u32 = 0x4010_5371; // _IOW('S', 0x71, struct sipc_start)

const SFD_CLOEXEC: i32 = 0o2_000_000;
const SFD_NONBLOCK: i32 = 0o4000;
const SIG_BLOCK: i32 = 0;
pub const SIGTERM: i32 = 15;
pub const SIGINT: i32 = 2;

/// glibc and musl: 1024 bits
#[repr(C, align(8))]
struct SigSet([u64; 16]);

extern "C" {
    // The type of the request differs between C libraries; both pass it in a
    // register whose upper half the kernel ignores.
    #[cfg(target_env = "musl")]
    fn ioctl(fd: i32, request: i32, ...) -> i32;
    #[cfg(not(target_env = "musl"))]
    fn ioctl(fd: i32, request: u64, ...) -> i32;
    fn poll(fds: *mut PollFd, n: u64, timeout: i32) -> i32;
    fn sigemptyset(set: *mut SigSet) -> i32;
    fn sigaddset(set: *mut SigSet, sig: i32) -> i32;
    fn sigprocmask(how: i32, set: *const SigSet, old: *mut SigSet) -> i32;
    fn signalfd(fd: i32, set: *const SigSet, flags: i32) -> i32;
}

fn check(ret: i32) -> io::Result<i32> {
    if ret < 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(ret)
    }
}

/// Stop the modem; afterwards its memory can be written.
pub fn hold(boot: &File) -> io::Result<()> {
    // SAFETY: an open file and a request without an argument
    check(unsafe { ioctl(boot.as_raw_fd(), SIPC_IOC_HOLD as _) }).map(drop)
}

/// Check the firmware, start it, wait until it talks: some seconds.
pub fn start(boot: &File, boot_size: u32, main_size: u32, sim_slots: u32) -> io::Result<()> {
    let arg = SipcStart { boot_size, main_size, sim_slots, reserved: 0 };
    // SAFETY: the kernel reads the 16 bytes the request number says
    check(unsafe { ioctl(boot.as_raw_fd(), SIPC_IOC_START as _, &arg as *const SipcStart) }).map(drop)
}

/// Wait for input, or `timeout` milliseconds; None: for ever.
pub fn wait(fds: &mut [PollFd], timeout: Option<u64>) -> io::Result<()> {
    let ms = timeout.map_or(-1, |t| t.min(i32::MAX as u64) as i32);
    // SAFETY: pointer and length of one slice
    match check(unsafe { poll(fds.as_mut_ptr(), fds.len() as u64, ms) }) {
        Err(e) if e.kind() == io::ErrorKind::Interrupted => {
            fds.iter_mut().for_each(|f| f.revents = 0);
            Ok(())
        }
        r => r.map(drop),
    }
}

/// SIGTERM and SIGINT as a file that becomes readable
pub fn signals() -> io::Result<File> {
    let mut set = SigSet([0; 16]);
    // SAFETY: SigSet is as large as sigset_t; signalfd returns a new file that
    // nothing else owns
    unsafe {
        check(sigemptyset(&mut set))?;
        check(sigaddset(&mut set, SIGTERM))?;
        check(sigaddset(&mut set, SIGINT))?;
        check(sigprocmask(SIG_BLOCK, &set, std::ptr::null_mut()))?;
        Ok(File::from_raw_fd(check(signalfd(-1, &set, SFD_CLOEXEC | SFD_NONBLOCK))?))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::os::unix::net::UnixStream;

    #[test]
    fn waits() {
        let (mut a, b) = UnixStream::pair().unwrap();
        let mut f = [PollFd { fd: b.as_raw_fd(), events: POLLIN, revents: 0 }];
        wait(&mut f, Some(1)).unwrap();
        assert_eq!(f[0].revents, 0);
        a.write_all(b"x").unwrap();
        wait(&mut f, None).unwrap();
        assert_eq!(f[0].revents, POLLIN);
        // not a modem
        let null = File::open("/dev/null").unwrap();
        assert!(hold(&null).is_err());
        assert!(start(&null, 1, 1, 1).is_err());
    }
}
