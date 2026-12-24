#!/usr/bin/python3
"""Keeps the two sound streams of a call running: voicestreams.py PLAYBACK CAPTURE [...]
(ALSA names, hw:0,2 hw:0,3). The DSP connects modem and codec while they run; what
they carry is silence (docs/AUDIO.md, "Calls"). A process of its own, so that
whatever happens to it or to the service ends the other's hold: it goes when its
standard input closes.

No sound server and no aplay: the streams are started with a stop threshold no
stream ever reaches and then need nothing from us, no wake-up either. Prints
"ready" once all run; ends with 1 when one cannot."""
import ctypes
import os
import select
import signal
import sys

PLAYBACK, CAPTURE = 0, 1
S16_LE, RW_INTERLEAVED = 2, 3
RATE, CHANNELS, BYTES = 48000, 2, 4
PERIOD, PERIODS = 4096, 4


class Alsa:
    def __init__(self):
        self.lib = ctypes.CDLL("libasound.so.2")
        self.lib.snd_strerror.restype = ctypes.c_char_p
        self.lib.snd_pcm_writei.restype = ctypes.c_long
        self.lib.snd_pcm_writei.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]

    def __call__(self, name, *args):
        result = getattr(self.lib, name)(*args)
        if result < 0:
            raise OSError("%s: %s" % (name, self.lib.snd_strerror(result).decode()))
        return result

    def open(self, name, direction):
        pcm = ctypes.c_void_p()
        self("snd_pcm_open", ctypes.byref(pcm), name.encode(), direction, 0)
        hw, sw, near = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int(0)
        rate, period, buffer = ctypes.c_uint(RATE), ctypes.c_ulong(PERIOD), ctypes.c_ulong(PERIOD * PERIODS)
        self("snd_pcm_hw_params_malloc", ctypes.byref(hw))
        self("snd_pcm_hw_params_any", pcm, hw)
        self("snd_pcm_hw_params_set_access", pcm, hw, RW_INTERLEAVED)
        self("snd_pcm_hw_params_set_format", pcm, hw, S16_LE)
        self("snd_pcm_hw_params_set_channels", pcm, hw, CHANNELS)
        self("snd_pcm_hw_params_set_rate_near", pcm, hw, ctypes.byref(rate), ctypes.byref(near))
        self("snd_pcm_hw_params_set_period_size_near", pcm, hw, ctypes.byref(period), ctypes.byref(near))
        self("snd_pcm_hw_params_set_buffer_size_near", pcm, hw, ctypes.byref(buffer))
        self("snd_pcm_hw_params", pcm, hw)
        self("snd_pcm_sw_params_malloc", ctypes.byref(sw))
        self("snd_pcm_sw_params_current", pcm, sw)
        end = ctypes.c_ulong()
        self("snd_pcm_sw_params_get_boundary", sw, ctypes.byref(end))
        self("snd_pcm_sw_params_set_start_threshold", pcm, sw, end)
        self("snd_pcm_sw_params_set_stop_threshold", pcm, sw, end)
        if direction == PLAYBACK:                       # and what was played is wiped, so it stays silent
            self("snd_pcm_sw_params_set_silence_threshold", pcm, sw, ctypes.c_ulong(0))
            self("snd_pcm_sw_params_set_silence_size", pcm, sw, end)
        self("snd_pcm_sw_params", pcm, sw)
        self("snd_pcm_prepare", pcm)
        if direction == PLAYBACK:
            self("snd_pcm_writei", pcm, bytes(period.value * BYTES), period)
        self("snd_pcm_start", pcm)
        return pcm


def main(names):
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    alsa, open_ones = Alsa(), []
    try:
        for i, name in enumerate(names):
            open_ones.append(alsa.open(name, CAPTURE if i % 2 else PLAYBACK))
    except (OSError, AttributeError) as e:
        print("voicestreams: %s" % e, file=sys.stderr, flush=True)
        return 1
    print("ready", flush=True)
    select.select([sys.stdin], [], [])
    for pcm in reversed(open_ones):
        alsa.lib.snd_pcm_drop(pcm)
        alsa.lib.snd_pcm_close(pcm)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
