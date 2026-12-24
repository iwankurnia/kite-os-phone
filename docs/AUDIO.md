# Sound on the Galaxy A8 (2018)

State, 24 December 2026: **nothing here has been heard on the phone yet.** Speaker and microphone playback are said to
work by the port this grew from, most of whose notes were written for its twin tablet; everything added since compiles
(run 51628918328 on `wip/audio`), no more. "Established" below means: read in Samsung's 4.4 kernel, this phone's Android 9 mixer files, or the strings of
its DSP firmware. "Guess" means what it says.

## How it fits together

```
PipeWire --hw:0,0--> RDMA0 --+
modem's voice task -> RDMA4 --+--> SIFS0 (mixer) --> UAIF0 --> COD3035X --> earpiece, headphones
                                      |  |
                                      |  +--------> UAIF3 --> TFA9872 --> speaker (left channel only)
                                      +--> RSRC0 -> WDMA0 --> shared memory --> Bluetooth core
COD3035X <-- 2 digital microphones, headset microphone
   +--> UAIF0 --> NSRC0 --> WDMA1 --hw:0,1--> PipeWire
             +--> NSRC1 --> WDMA2 --> modem's voice task
```

All in the box "ABOX", a Cortex-A7 with its own firmware (`calliope_*.bin`). Linux sets the routes with ALSA controls.

| Part | File |
|---|---|
| Sound card, PCM numbers | `devices/samsung-jackpotlte/drivers/sound/jackpotlte-sound.c` |
| Routes and gains as UCM profiles | `devices/samsung-jackpotlte/ucm/` (install over `/usr/share/alsa/ucm2`) |
| Speaker filter for PipeWire | `devices/samsung-jackpotlte/pipewire/` |
| Headset jack | patch 0200, `sound/soc/codecs/cod3035x-jack.c` |
| Call sound, interface for the modem driver | patch 0201, `include/sound/samsung/abox_modem.h` |
| Bluetooth call sound | patch 0205 |
| Amplifier | `chips/tfa98xx/` |

Android's files for this phone are in `exynos7885-dev/proprietary_vendor_samsung_jackpotlte` (lineage-18.1):
`mixer_paths.xml`, `mixer_gains.xml`, `Tfa9872.cnt`. They state no licence and stay out of this repository; what is
used from them are single values, named with their source.

## What works how

| | State | Source |
|---|---|---|
| Speaker | played in the port; route changed since (SIFS0 directly, so that call sound reaches it too) | port, `mixer_paths.xml` |
| Main microphone | recorded in the port | port |
| Second microphone | route and gain set, untried | `dev-2nd-mic` |
| Microphones in a call | both at once, one on each side, louder than for recordings; headset 1 step up, its bias chopped | `incall_nb-handset-mic`, `-headset-mic` and their gains |
| Earpiece | route and gain set, untried | `dev-handset` |
| Headphones, headset microphone | route and gain set, untried | `dev-headset`, `dev-headset-mic` |
| Plug, headset type, four buttons, moisture | written after Samsung's driver, untried | `cod3035x.c` 3180 to 5180 |
| Volume | in PipeWire (software); the codec's gains stay at Samsung's | `mixer_gains.xml` |
| Mixer after a restart | always as `init.conf` says: `alsactl` saves nothing (`alsa-restore.service.d` in the device package) | |
| Calls | DSP side done, needs the modem driver, untried | below |
| Calls over Bluetooth | connected through, untried | below |

The PCMs accept **48 kHz, stereo, S16_LE only**: the firmware crashes when a sound server tries formats one by one.

The codec's settings in the port's device tree were the Galaxy A7's and the tablet's (`use-lassenA`, receiver current,
debounce, feature flag are in `exynos7885-a7y18lte_common.dtsi`, not in this phone's). They are gone. **If the
headphones or the earpiece are silent or distorted, put `samsung,lassen-a;` back first and tell us.**

## Speaker safety

Samsung feeds this speaker from an 8.5 V boost converter (`SetHWConfig_8V5.msg` in `Tfa9872.cnt`) and lets a model of it
on the DSP (`tfadsp.bin`) limit coil temperature and cone travel, measured over the amplifier's current and voltage
sensing. We have the amplifier but not the protection. At 8 ohm (an assumption: the fields for it in the `.speaker` file are empty) 8.5 V peak is 4.5 W, several times what a speaker this size stands.

What holds instead, in this order:

1. **Driver, always:** the boost is off (`DCA` = 0, "follower mode"). The output cannot pass the battery voltage: about
   1.1 W for a sine at 4.2 V into 8 ohm. Clipping could still double that, so:
2. **Driver, always:** gain at most 8 dB, set to 6 dB (`nxp,max-speaker-gain = <2>`, UCM 0). Samsung's 12 dB belongs to
   8.5 V; half the voltage takes half the gain. That full scale then just reaches the battery voltage is a **guess**:
   the chip's gain in volts is not documented. Test 2 settles it. `Tfa9872.cnt`, taken apart, agrees with this side of it:
   12 dB (`TDMSPKG` 6) for both of its profiles, the boost on (`DCA` 1) for music and **off for `mono.cal`**, with which
   Samsung measures the speaker. So Samsung, too, drives it from the battery alone, at twice our gain, though not for long.
3. **PipeWire filter:** high pass at 300 Hz, where the cone would travel without giving sound, and a limit at -3 dBFS.

Calls bypass 3, which is acceptable: telephone sound has nothing below 50 Hz (wide band) or 300 Hz (narrow band).
Cost: 6 to 9 dB quieter than Android. **Do not raise the gain or enable the boost to get it back**; the way is Samsung's
protection, and it looks portable:

- Route: `ABOX ERAP info DSM On` 1, `NSRC3` = UAIF3 (sensing), `SPUS OUT7` -> `SIFS1` -> `UAIF SPK3`.
- The `.msg`, `.speaker` and `.vstep` parts of `Tfa9872.cnt` go to the DSP as they are: copied to `0x80582000`, then
  `IPC_ERAP` / `REALTIME_EXTRA` with `0x1001` and the length; the answer has `0x2001` (`abox_synchronized_ipc.c`).
  Order and the coil's calibration value: `tfa_container.c`, `tfa_dsp.c`.
- About two days and a phone on the desk. Until the DSP confirms that it limits, the boost has to stay off.

## Calls

**Established.** The modem's image has a part "VSS", its voice software. It runs on the ABOX, out of 7 MiB behind the
modem's own memory (`0xfcd00000`), which the DSP sees at `0xa0000000` (`abox.c`, `IOVA_VSS_FIRMWARE`). The port started
the DSP with `vss=0`, at which its firmware says "Skip VSS task init": no call could ever have had sound. Now the area is
mapped before the DSP boots and the argument is left out, as on Android. The DSP waits for `ABOX_START_VSS`.

**What the modem side has to do** (`abox_modem.h`): load the VSS part to `abox_modem_voice_area()`,
`abox_modem_reset()` before each start of the modem, `abox_modem_online()` once it is up.

**What the call daemon has to do**, from the first ring-back tone to the end of the call:

1. Profile "Voice Call" (`wpctl set-profile`, or `alsaucm set _verb "Voice Call"`); device by jack and loudspeaker key.
2. Open `hw:0,2` for playback and `hw:0,3` for capture, 48 kHz S16 stereo, and **start** both. They carry silence; the
   DSP uses their start and stop. For a test `aplay` and `arecord` do (below); a daemon sets `stop_threshold` to the
   boundary, so that it need not write.
   With Bluetooth also `hw:0,4` and `hw:0,5`, **with a buffer of 8192 bytes at most**: the DSP then uses the Bluetooth
   core's own ring, and patch 0505 refuses more.
3. Tell the modem over its own protocol: sound path, volume, mute (IPC SND, `s10modem/docs/results/07`).
4. Keep the phone from suspending: the back ends stop with the system (the amplifier buzzed otherwise).

**Guesses.** That the DSP boots with an empty voice area (a phone does that at every start, but there the last voice
software may still be in memory). That RDMA4 and WDMA2 need no particular period size. If the DSP does not come up
any more, `snd_soc_abox.vss=0` on the kernel command line gives the old behaviour.

**Echo and noise in calls** are the modem's voice software's work: Samsung's call paths set no other processing, only
`ABOX Sound Type` (VOICE, SPEAKER, HEADSET, BTVOICE), which UCM does. For internet calls Samsung uses a library in the
DSP (Fortemedia, `AP_AUDIO_SLSI.bin`), not set up here; PipeWire's `module-echo-cancel` (WebRTC) stands in, loaded only
while a call programme records.

## Bluetooth headsets in calls

**Established.** The firmware has no way to Linux for call sound; it exchanges it with the DSP in a 4 MiB area that both
reach. The port had all of Samsung's code for that except the registration and the memory. Both are in now (patch 0205).
Routes from `route-bt-sco-playback`, `-tx`, `route-cp-bt-sco-tx`.

**Not known.** Whether Linux has to run `hw:0,4` and `hw:0,5` or the DSP starts them; try without them first. Whether
wide band (mSBC) is negotiated. BlueZ must bring the SCO link up without sending data: `bluez5.hw-offload-sco = true` in
WirePlumber. Music to headsets (A2DP) does not go this way and is not affected.

## Power

The DSP never sleeps (`pm_runtime_forbid`): without Samsung's power domain driver a second start ran over the first. It
idles at its lowest clock. What that costs is not known; measure it (power track: battery current with
`snd_soc_abox.enable=0` on the command line against without). The jack costs nothing while idle: it is interrupt only.

## Tests on the phone, in this order

Before: phone at 30 % or more, **no ear on the phone** until test 4 is done, volume down. Send
`dmesg | grep -iE 'abox|cod3035|tfa|jack|calliope'` with every failure.

```bash
# 1. The card is there and the DSP runs with its voice task
cat /proc/asound/cards; aplay -l; arecord -l           # SM-A530F, playback 0 2 4, capture 1 3 5
dmesg | grep -i 'voice task on\|modem voice area\|Calliope did not boot'
#    No card or "did not boot": boot once with snd_soc_abox.vss=0 and say whether it is back.

# 2. Speaker: quiet first. Listen for rasping; stop at the first sign.
alsaucm -c hw:0 set _verb HiFi set _enadev Speaker
sox -n -r 48000 -c 2 -b 16 /tmp/q.wav synth 3 sine 1000 gain -30; aplay -D hw:0,0 /tmp/q.wav
sox -n -r 48000 -c 2 -b 16 /tmp/m.wav synth 3 sine 1000 gain -12; aplay -D hw:0,0 /tmp/m.wav
#    Then record it with another phone at -12, -6, -3 dB: harmonics that jump up show where the
#    amplifier clips. Full scale only if -3 dB is clean, one second long.

# 3. Microphones, one after the other: speak at the bottom, then at the top
alsaucm -c hw:0 set _verb HiFi set _enadev Mic1; arecord -D hw:0,1 -r48000 -fS16_LE -c2 -d5 /tmp/1.wav
alsaucm -c hw:0 set _verb HiFi set _enadev Mic2; arecord -D hw:0,1 -r48000 -fS16_LE -c2 -d5 /tmp/2.wav

# 4. Earpiece: at arm's length first
alsaucm -c hw:0 set _verb HiFi set _enadev Earpiece; aplay -D hw:0,0 /tmp/q.wav; aplay -D hw:0,0 /tmp/m.wav

# 5. Headset: plug in and out, press every button, then headphones without a microphone
evtest /dev/input/by-path/*Headset*    # or pick "SM-A530F Headset Jack" from the list
amixer -c0 contents | grep -A2 'Jack'
#    The kernel log says "headset jack: headset (NNNN)": note the number for each headset.
#    Interrupts must not run away: watch cod3035x-jack in /proc/interrupts for ten seconds.

# 6. PipeWire switches by itself: play music, plug in, plug out
wpctl status

# 7. A call (needs the modem): once it rings at the other end
alsaucm -c hw:0 set _verb "Voice Call" set _enadev Earpiece set _enadev Mic1
aplay -D hw:0,2 -r48000 -fS16_LE -c2 /dev/zero & arecord -D hw:0,3 -r48000 -fS16_LE -c2 /dev/null &
#    Both ways? Then Speaker, then Headphones with Headset. Note echo at the other end.

# 8. The same with a Bluetooth headset connected: _enadev Bluetooth. If silent, run hw:0,4 and hw:0,5 too.
```
