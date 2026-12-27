//! The sound server, as the pages of KiteOS's browser get it.
//!
//! WebKitGTK gives the process of every page the socket of the sound server ("Pulse doesn't restrict clients atm", says
//! its source). So a page that has found a hole in the engine could record the microphone and what other apps play, read
//! the names of songs, move and mute what is not its own. PipeWire's rules for clients do not help: its Pulse server
//! takes what a client says of itself over what it has found out (message.c, read_props), so a rule can be lied to.
//!
//! This program stands in between. It listens on a socket of the browser's own, the only one that is put into a page's
//! sandbox (PULSE_SERVER), knows from the kernel which process has connected, and hands on what is needed to play. To
//! record is refused unless the browser has named that very process, which it does after somebody has said yes. And it
//! tells the server the true number of that process, which inside its sandbox believes to be number 2: by it KiteOS knows
//! that the browser plays, and does not pause it.
//!
//!     kite-browser-sound SERVER_SOCKET       descriptor 3: the socket it listens on (made by the browser)
//!     stdin, a line each:   +PID  this process may record      -PID  no more: a recording that runs is ended
//!     stdout: the same line, when it counts
//!
//! It ends when its stdin does. What a page sends is a stranger's: every length is checked, nothing is stored but numbers.

use std::collections::HashSet;
use std::io::{BufRead, Read, Write};
use std::net::Shutdown;
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::net::{UnixListener, UnixStream};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError, Weak};

const CONTROL: u32 = u32::MAX; // the channel of a frame that is a command
const HEAD: usize = 20;
const MOST_COMMAND: usize = 1 << 20;
const MOST_DATA: usize = 16 << 20; // PulseAudio's own limit
const NO_ACCESS: u32 = 1; // PA_ERR_ACCESS
const MOST_EACH: usize = 16; // connections of one process
const MOST_ALL: usize = 256;

// Commands, by their numbers in PulseAudio's native-common.h
const ERROR: u32 = 0;
const REPLY: u32 = 2;
const CREATE_PLAYBACK: u32 = 3;
const CREATE_RECORD: u32 = 5;
const DELETE_RECORD: u32 = 6;
const AUTH: u32 = 8;
const SET_CLIENT_NAME: u32 = 9;
const UPDATE_CLIENT: u32 = 82;
const GET_SINK_INPUT: u32 = 29;
const SET_SINK_INPUT_VOLUME: u32 = 37;
const SET_SINK_INPUT_MUTE: u32 = 69;
const EVENT: u32 = 66;

/// What playing needs, and what only touches streams of the connection itself. Left out, so refused: lists of other
/// programs and their streams, volume and choice of devices, samples, modules, ending or moving what is not one's own.
fn harmless(command: u32) -> bool {
    matches!(command,
        CREATE_PLAYBACK | 4 | DELETE_RECORD | AUTH | SET_CLIENT_NAME | 10 | 11 | 12 | 13 | 14     // streams, sign in, name, look up, drain, state
        | 20..=24                                                                   // the server, its outputs and inputs
        | 35 | 41..=43 | 46 | 47 | 57..=60 | 72..=75 | 80..=85)                     // events, own streams: cork, flush, name, buffer, rate
}

/// What is known of one connection; both directions look at it.
#[derive(Default)]
struct Known {
    playing: HashSet<u32>,   // tags of streams that were asked for
    recording: HashSet<u32>, // ... to record
    own: HashSet<u32>,       // the server's numbers of its own streams that play
    records: HashSet<u32>,   // channels of its own recordings
}

fn number(data: &[u8], at: usize) -> Option<u32> {
    (data.get(at) == Some(&b'L')).then_some(())?;
    Some(u32::from_be_bytes(data.get(at + 1..at + 5)?.try_into().ok()?))
}

fn word(head: &[u8], n: usize) -> u32 {
    u32::from_be_bytes([head[4 * n], head[4 * n + 1], head[4 * n + 2], head[4 * n + 3]])
}

/// What a program says of itself, of one of its streams, or wants to be forgotten: who it is, only we say. The names are made
/// others in their place (a line after the end of the list, or a stream's own line, would have counted in place of ours).
fn nameless(body: &mut [u8]) {
    for name in [b"application.process.id\0" as &[u8], b"application.id\0"] {
        for at in 0..body.len().saturating_sub(name.len() - 1) {
            if body[at..].starts_with(name) {
                body[at + name.len() - 2] = b'_';
            }
        }
    }
}

/// What a program says of itself ends with an empty name: before that, two lines that count more than those before them.
fn truly(frame: &mut Vec<u8>, pid: i32) {
    if frame.pop_if(|last| *last == b'N').is_none() {
        return; // (an old client, which says only its name)
    }
    for (name, value) in [("application.process.id", pid.to_string()), ("application.id", "org.kiteos.Browser".to_owned())] {
        let length = (value.len() as u32 + 1).to_be_bytes();
        for part in [b"t" as &[u8], name.as_bytes(), b"\0L", &length, b"x", &length, value.as_bytes(), b"\0"] {
            frame.extend_from_slice(part);
        }
    }
    frame.push(b'N');
    let length = (frame.len() - HEAD) as u32;
    frame[..4].copy_from_slice(&length.to_be_bytes());
}

fn refusal(tag: u32, out: &mut Vec<u8>) {
    for n in [15, CONTROL, 0, 0, 0] {
        out.extend_from_slice(&n.to_be_bytes());
    }
    for n in [ERROR, tag, NO_ACCESS] {
        out.push(b'L');
        out.extend_from_slice(&n.to_be_bytes());
    }
}

/// From the page: TO_SERVER is handed on, BACK answers the page itself.
#[derive(Default)]
struct Asked {
    pid: i32,
    waiting: Vec<u8>,
    through: usize, // so much of a frame with sound is still to come
}

impl Asked {
    fn feed(&mut self, mut data: &[u8], may_record: &dyn Fn() -> bool, known: &mut Known, to_server: &mut Vec<u8>, back: &mut Vec<u8>) -> Result<(), &'static str> {
        loop {
            if self.through > 0 {
                let n = self.through.min(data.len());
                to_server.extend_from_slice(&data[..n]);
                self.through -= n;
                data = &data[n..];
            }
            if data.is_empty() {
                return Ok(());
            }
            let wanted = if self.waiting.len() < HEAD { HEAD } else { HEAD + word(&self.waiting, 0) as usize };
            let n = (wanted - self.waiting.len()).min(data.len());
            self.waiting.extend_from_slice(&data[..n]);
            data = &data[n..];
            if self.waiting.len() < HEAD {
                return Ok(());
            }
            let (length, channel) = (word(&self.waiting, 0) as usize, word(&self.waiting, 1));
            // the last word of a frame's head: how sound is put in line (its lowest byte), and marks for shared memory
            if word(&self.waiting, 4) & if channel == CONTROL { !0 } else { !0xff } != 0 {
                return Err("shared memory was never agreed on");
            }
            if channel != CONTROL {
                if length > MOST_DATA {
                    return Err("a frame that is too long");
                }
                to_server.append(&mut self.waiting);
                self.through = length;
            } else if length > MOST_COMMAND {
                return Err("a command that is too long");
            } else if self.waiting.len() == HEAD + length {
                self.command(may_record, known, to_server, back)?;
                self.waiting.clear();
            }
        }
    }

    fn command(&mut self, may_record: &dyn Fn() -> bool, known: &mut Known, to_server: &mut Vec<u8>, back: &mut Vec<u8>) -> Result<(), &'static str> {
        let body = &mut self.waiting[HEAD..];
        let (Some(command), Some(tag)) = (number(body, 0), number(body, 5)) else {
            return Err("not a command");
        };
        let first = number(body, 10);
        let good = match command {
            CREATE_RECORD => may_record(),
            // of its own streams only: another's tells what somebody listens to
            GET_SINK_INPUT | SET_SINK_INPUT_VOLUME | SET_SINK_INPUT_MUTE => first.is_some_and(|n| known.own.contains(&n)),
            _ => harmless(command),
        };
        if !good {
            refusal(tag, back);
            return Ok(());
        }
        match command {
            AUTH => {
                let version = first.ok_or("not a sign-in")? & 0xffff; // (the upper bits offer shared memory)
                body[11..15].copy_from_slice(&version.to_be_bytes());
            }
            CREATE_PLAYBACK => _ = known.playing.insert(tag),
            CREATE_RECORD => _ = known.recording.insert(tag),
            DELETE_RECORD => _ = first.is_some_and(|n| known.records.remove(&n)),
            _ => {}
        }
        if matches!(command, CREATE_PLAYBACK | CREATE_RECORD | SET_CLIENT_NAME | 80..=85) {
            nameless(&mut self.waiting[HEAD..]);
        }
        if known.playing.len() + known.recording.len() + known.own.len() > 4096 {
            return Err("too many streams");
        }
        if matches!(command, SET_CLIENT_NAME | UPDATE_CLIENT) {
            truly(&mut self.waiting, self.pid);
        }
        to_server.extend_from_slice(&self.waiting);
        Ok(())
    }
}

/// From the server: whole frames only, so that a refusal can stand between two of them.
#[derive(Default)]
struct Answered {
    waiting: Vec<u8>,
}

impl Answered {
    fn feed(&mut self, data: &[u8], known: &mut Known, out: &mut Vec<u8>) -> Result<(), &'static str> {
        self.waiting.extend_from_slice(data);
        let mut at = 0;
        while self.waiting.len() - at >= HEAD {
            let length = word(&self.waiting[at..], 0) as usize;
            if length > MOST_DATA {
                return Err("the server sent a frame that is too long");
            }
            if self.waiting.len() - at < HEAD + length {
                break;
            }
            let frame = &self.waiting[at..at + HEAD + length];
            if word(frame, 1) != CONTROL || Self::for_it(&frame[HEAD..], known) {
                out.extend_from_slice(frame);
            }
            at += HEAD + length;
        }
        self.waiting.drain(..at);
        Ok(())
    }

    fn for_it(body: &[u8], known: &mut Known) -> bool {
        let (command, tag) = (number(body, 0), number(body, 5));
        match (command, tag) {
            (Some(REPLY), Some(tag)) => {
                if known.playing.remove(&tag) {
                    known.own.extend(number(body, 15));
                } else if known.recording.remove(&tag) {
                    known.records.extend(number(body, 10));
                }
                true
            }
            (Some(ERROR), Some(tag)) => {
                known.playing.remove(&tag);
                known.recording.remove(&tag);
                true
            }
            // "a stream came, changed, went": of others it would tell when somebody plays something
            (Some(EVENT), _) => match (number(body, 10), number(body, 15)) {
                (Some(kind), Some(which)) => !matches!(kind & 15, 2 | 3 | 5) || kind & 15 == 2 && known.own.contains(&which),
                _ => false,
            },
            _ => true,
        }
    }
}

struct Connection {
    pid: i32,
    page: UnixStream,
    server: UnixStream,
    known: Mutex<Known>,
    to_page: Mutex<()>,
}

impl Connection {
    fn end(&self) {
        _ = self.page.shutdown(Shutdown::Both);
        _ = self.server.shutdown(Shutdown::Both);
    }

    fn tell_page(&self, data: &[u8]) -> bool {
        let _turn = lock(&self.to_page);
        data.is_empty() || (&self.page).write_all(data).is_ok()
    }
}

fn lock<T>(what: &Mutex<T>) -> MutexGuard<'_, T> {
    what.lock().unwrap_or_else(PoisonError::into_inner)
}

#[derive(Default)]
struct Guard {
    may_record: Mutex<HashSet<i32>>,
    open: Mutex<Vec<Weak<Connection>>>,
}

impl Guard {
    fn asks(&self, c: &Connection) {
        let (mut asked, mut to_server, mut back, mut buffer) = (Asked { pid: c.pid, ..Default::default() }, Vec::new(), Vec::new(), vec![0u8; 1 << 16]);
        while let Ok(n @ 1..) = (&c.page).read(&mut buffer) {
            let allowed = || lock(&self.may_record).contains(&c.pid);
            if let Err(why) = asked.feed(&buffer[..n], &allowed, &mut lock(&c.known), &mut to_server, &mut back) {
                eprintln!("kite-browser-sound: process {}: {why}", c.pid);
                break;
            }
            if (&c.server).write_all(&to_server).is_err() || !c.tell_page(&back) {
                break;
            }
            to_server.clear();
            back.clear();
        }
        c.end();
    }

    fn answers(&self, c: &Connection) {
        let (mut answered, mut out, mut buffer) = (Answered::default(), Vec::new(), vec![0u8; 1 << 16]);
        while let Ok(n @ 1..) = (&c.server).read(&mut buffer) {
            if answered.feed(&buffer[..n], &mut lock(&c.known), &mut out).is_err() || !c.tell_page(&out) {
                break;
            }
            out.clear();
        }
        c.end();
    }

    fn take(self: &Arc<Self>, page: UnixStream, server: &str) -> std::io::Result<()> {
        let pid = peer(&page)?;
        {
            let mut open = lock(&self.open);
            open.retain(|c| c.strong_count() > 0);
            let of_it = open.iter().filter(|c| c.upgrade().is_some_and(|c| c.pid == pid)).count();
            if open.len() >= MOST_ALL || of_it >= MOST_EACH {
                return Ok(()); // (dropped: it hangs up)
            }
        }
        let c = Arc::new(Connection { pid, page, server: UnixStream::connect(server)?, known: Mutex::default(), to_page: Mutex::default() });
        lock(&self.open).push(Arc::downgrade(&c));
        let (guard, one) = (Arc::clone(self), Arc::clone(&c));
        thread(move || guard.asks(&one))?;
        let guard = Arc::clone(self);
        if let Err(why) = thread(move || guard.answers(&c)) {
            lock(&self.open).iter().filter_map(Weak::upgrade).filter(|c| c.pid == pid).for_each(|c| c.end());
            return Err(why);
        }
        Ok(())
    }

    fn told(&self, line: &str) -> bool {
        let Ok(pid) = line.get(1..).unwrap_or("").parse() else { return false };
        match line.as_bytes()[0] {
            b'+' => _ = lock(&self.may_record).insert(pid),
            b'-' => {
                lock(&self.may_record).remove(&pid);
                for c in lock(&self.open).iter().filter_map(Weak::upgrade).filter(|c| c.pid == pid) {
                    let known = lock(&c.known);
                    if !(known.recording.is_empty() && known.records.is_empty()) {
                        c.end();
                    }
                }
            }
            _ => return false,
        }
        true
    }
}

fn thread(work: impl FnOnce() + Send + 'static) -> std::io::Result<()> {
    std::thread::Builder::new().stack_size(128 << 10).spawn(work).map(drop)
}

unsafe extern "C" {
    fn getsockopt(fd: i32, level: i32, name: i32, value: *mut [i32; 3], length: *mut u32) -> i32;
}

/// The process at the other end, as the kernel saw it when it connected, in our own numbers.
fn peer(stream: &UnixStream) -> std::io::Result<i32> {
    const SOL_SOCKET: i32 = 1;
    const SO_PEERCRED: i32 = 17;
    let (mut who, mut length) = ([0i32; 3], 12u32);
    // SAFETY: both point to what the kernel is told they are, and it writes no more than LENGTH.
    match unsafe { getsockopt(stream.as_raw_fd(), SOL_SOCKET, SO_PEERCRED, &mut who, &mut length) } {
        0 if who[0] > 0 => Ok(who[0]),
        _ => Err(std::io::Error::last_os_error()),
    }
}

fn main() {
    let Some(server) = std::env::args().nth(1) else {
        eprintln!("usage: kite-browser-sound SERVER_SOCKET   (the browser starts it)");
        std::process::exit(2);
    };
    let guard = Arc::new(Guard::default());
    // The browser itself looks for microphones before it asks a person
    lock(&guard.may_record).insert(std::os::unix::process::parent_id() as i32);
    // SAFETY: the browser has made it and gives it away.
    let listener = unsafe { UnixListener::from_raw_fd(3) };
    let one = Arc::clone(&guard);
    thread(move || {
        for page in listener.incoming() {
            match page.and_then(|page| one.take(page, &server)) {
                Ok(()) => {}
                Err(why) => {
                    eprintln!("kite-browser-sound: {why}");
                    std::thread::sleep(std::time::Duration::from_millis(100)); // (no sound server, or no descriptors left)
                }
            }
        }
    })
    .expect("a thread");
    let mut out = std::io::stdout();
    for line in std::io::stdin().lock().lines().map_while(Result::ok) {
        if guard.told(&line) {
            _ = writeln!(out, "{line}").and_then(|()| out.flush());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame(command: u32, tag: u32, more: &[u32]) -> Vec<u8> {
        let mut out = vec![];
        for n in [10 + 5 * more.len() as u32, CONTROL, 0, 0, 0] {
            out.extend_from_slice(&n.to_be_bytes());
        }
        for n in [command, tag].iter().chain(more) {
            out.push(b'L');
            out.extend_from_slice(&n.to_be_bytes());
        }
        out
    }

    /// What the server gets and what the page is answered, sent in pieces of SIZE.
    fn ask(data: &[u8], may: bool, known: &mut Known, size: usize) -> (Vec<u8>, Vec<u8>) {
        let (mut asked, mut out, mut back) = (Asked::default(), vec![], vec![]);
        for piece in data.chunks(size) {
            asked.feed(piece, &|| may, known, &mut out, &mut back).unwrap();
        }
        (out, back)
    }

    #[test]
    fn to_record_takes_a_yes() {
        for size in [1, 7, 20, 4096] {
            let known = &mut Known::default();
            let (out, back) = ask(&frame(CREATE_RECORD, 9, &[]), false, known, size);
            assert_eq!((out.len(), &back), (0, &frame(ERROR, 9, &[NO_ACCESS])));
            let (out, back) = ask(&frame(CREATE_RECORD, 9, &[]), true, known, size);
            assert_eq!((out, back.len()), (frame(CREATE_RECORD, 9, &[]), 0));
            assert!(known.recording.contains(&9));
        }
    }

    #[test]
    fn others_streams_and_the_server_are_left_alone() {
        // samples, modules, default devices, volumes, kill, move, extension, cards, messages; other programs' streams
        for command in [15, 18, 25, 26, 27, 28, 30, 31, 32, 34, 36, 38, 39, 40, 44, 45, 48, 49, 50, 51, 52, 67, 68, 70, 71, 87, 88, 89, 90, 96, 97, 98, 99, 100, 101, 103, 104, 105, 7777] {
            assert_eq!(ask(&frame(command, 1, &[3]), true, &mut Known::default(), 4096).0.len(), 0, "{command}");
        }
        let known = &mut Known::default();
        ask(&frame(CREATE_PLAYBACK, 5, &[]), false, known, 4096);
        let mut out = vec![];
        Answered::default().feed(&frame(REPLY, 5, &[0, 71, 0]), known, &mut out).unwrap(); // its channel 0 is the server's 71
        assert_eq!(ask(&frame(SET_SINK_INPUT_VOLUME, 6, &[71]), false, known, 4096).1.len(), 0);
        assert_eq!(ask(&frame(SET_SINK_INPUT_VOLUME, 6, &[70]), false, known, 4096).0.len(), 0);
        out.clear();
        let news: Vec<u8> = [(2, 71), (2, 70), (3, 9), (5, 9), (0x10, 1)].iter().flat_map(|&(kind, which)| frame(EVENT, u32::MAX, &[kind, which])).collect();
        let mut answered = Answered::default();
        for piece in news.chunks(11) {
            answered.feed(piece, known, &mut out).unwrap();
        }
        assert_eq!(out, [frame(EVENT, u32::MAX, &[2, 71]), frame(EVENT, u32::MAX, &[0x10, 1])].concat());
    }

    #[test]
    fn sound_goes_through_and_shared_memory_does_not() {
        let known = &mut Known::default();
        let mut sound: Vec<u8> = [5u32, 0, 0, 0, 3].iter().flat_map(|n| n.to_be_bytes()).collect();
        sound.extend_from_slice(b"music");
        let all = [frame(AUTH, 0, &[0xc000_0023]), sound.clone(), frame(41, 2, &[0])].concat();
        for size in [1, 3, 24, 4096] {
            let (out, back) = ask(&all, false, known, size);
            assert_eq!((out, back.len()), ([frame(AUTH, 0, &[0x23]), sound.clone(), frame(41, 2, &[0])].concat(), 0));
        }
        let mut shared: Vec<u8> = [8u32, 0, 0, 0, 0x8000_0000].iter().flat_map(|n| n.to_be_bytes()).collect();
        shared.extend_from_slice(&[0; 8]);
        assert!(Asked::default().feed(&shared, &|| true, known, &mut vec![], &mut vec![]).is_err());
    }

    #[test]
    fn it_is_known_by_its_true_number() {
        let mut said = frame(SET_CLIENT_NAME, 1, &[]);
        said.extend_from_slice(b"Pt" as &[u8]);
        said.extend_from_slice(b"application.process.id\0L\0\0\0\x02x\0\0\0\x022\0N");
        let length = (said.len() - HEAD) as u32;
        said[..4].copy_from_slice(&length.to_be_bytes());
        let (mut asked, mut out) = (Asked { pid: 4711, ..Default::default() }, vec![]);
        asked.feed(&said, &|| false, &mut Known::default(), &mut out, &mut vec![]).unwrap();
        assert_eq!(word(&out, 0) as usize, out.len() - HEAD);
        let text = String::from_utf8_lossy(&out).into_owned();
        assert!(!text.contains("id\0L\0\0\0\x02x\0\0\0\x022"), "{text:?}");
        assert!(text.contains("4711") && text.contains("org.kiteos.Browser\0") && out.ends_with(b"N"), "{text:?}");
    }

    #[test]
    fn nobody_says_who_a_stream_is_but_us() {
        let line = b"tapplication.process.id\0L\0\0\0\x03x\0\0\0\x0399\0N";
        for command in [CREATE_PLAYBACK, CREATE_RECORD, SET_CLIENT_NAME, 80, 81, UPDATE_CLIENT, 85] {
            // the list ends, and more comes after it: ours would stand behind the end
            let mut said = frame(command, 1, &[]);
            for part in [b"P" as &[u8], line, line] {
                said.extend_from_slice(part);
            }
            let length = (said.len() - HEAD) as u32;
            said[..4].copy_from_slice(&length.to_be_bytes());
            let (mut asked, mut out) = (Asked { pid: 4711, ..Default::default() }, vec![]);
            asked.feed(&said, &|| true, &mut Known::default(), &mut out, &mut vec![]).unwrap();
            let text = String::from_utf8_lossy(&out).into_owned();
            assert!(!text.contains("process.id\0L\0\0\0\x03x\0\0\0\x0399"), "{command}: {text:?}");
            assert_eq!(word(&out, 0) as usize, out.len() - HEAD);
        }
        let mut short = *b"application.id";
        nameless(&mut short);
        nameless(&mut []);
    }

    /// A page that has taken over its process, by the ten thousand: whatever it sends in whatever pieces, the server gets
    /// whole frames only, none but harmless commands, and hears nobody call themselves something.
    #[test]
    fn whatever_is_sent() {
        let mut state = 0x9e37_79b9_7f4a_7c15u64;
        let mut random = |below: u32| {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 33) as u32 % below
        };
        let parts: [&[u8]; 9] = [b"P", b"N", b"tapplication.process.id\0L\0\0\0\x02x\0\0\0\x027\0", b"tapplication.id\0", b"L\0\0\0\x07", b"\xff", b"x\xff\xff\xff\xff", b"t", b"L"];
        for _ in 0..20_000 {
            let mut sent = vec![];
            for _ in 0..1 + random(5) {
                let mut one = frame(random(110), random(4), &[]);
                for _ in 0..random(5) {
                    one.extend_from_slice(parts[random(9) as usize]);
                }
                let length = (one.len() - HEAD) as u32;
                one[..4].copy_from_slice(&length.to_be_bytes());
                if random(4) == 0 {
                    one[4..8].copy_from_slice(&random(3).to_be_bytes()); // sound
                }
                if random(9) == 0 {
                    let at = random(one.len() as u32) as usize;
                    one[at] = random(256) as u8;
                }
                sent.extend_from_slice(&one);
            }
            let (known, may) = (&mut Known::default(), random(2) == 0);
            let (mut asked, mut out, mut back) = (Asked { pid: 4711, ..Default::default() }, vec![], vec![]);
            let mut rest = &sent[..];
            while !rest.is_empty() {
                let n = (1 + random(40) as usize).min(rest.len());
                if asked.feed(&rest[..n], &|| may, known, &mut out, &mut back).is_err() {
                    break;
                }
                rest = &rest[n..];
            }
            let mut at = 0;
            while at + HEAD <= out.len() {
                let (length, channel) = (word(&out[at..], 0) as usize, word(&out[at..], 1));
                let Some(body) = out.get(at + HEAD..at + HEAD + length) else {
                    assert!(channel != CONTROL, "half a command");
                    break;
                };
                if channel == CONTROL {
                    let command = number(body, 0).unwrap();
                    assert!(harmless(command) || command == CREATE_RECORD && may, "{command}");
                    let text = String::from_utf8_lossy(body);
                    assert!(!text.contains("process.id\0L\0\0\0\x02x\0\0\0\x027"), "{text:?}");
                }
                at += HEAD + length;
            }
        }
    }

    #[test]
    fn nonsense_ends_it() {
        let known = &mut Known::default();
        for data in [vec![0xff; 40], [[0, 0, 0, 4], [0xff; 4], [0; 4], [0; 4], [0; 4], *b"what"].concat(), [[0xff, 0, 0, 0], [0, 0, 0, 1], [0; 4], [0; 4], [0; 4]].concat()] {
            assert!(Asked::default().feed(&data, &|| true, known, &mut vec![], &mut vec![]).is_err(), "{data:?}");
        }
        let mut empty: Vec<u8> = vec![0; 4]; // a command without a word in it
        empty.extend_from_slice(&[0xff; 4]);
        empty.extend_from_slice(&[0; 12]);
        assert!(Asked::default().feed(&[empty, vec![1]].concat(), &|| true, known, &mut vec![], &mut vec![]).is_err());
    }
}
