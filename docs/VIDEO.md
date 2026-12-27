# Video decoding in hardware: the MFC of the Exynos 7885

**State:** see "Proven and not" below. Nothing here has run on a phone. Everything is switched off until somebody
switches it on by hand on a running phone.

## What it is
The Exynos 7885 has Samsung's codec block **MFC version 11.2** (`ip_ver = <16>` in the vendor's `exynos7885.dtsi` is
`IP_VER_MFC_7K_0` in `s5p_mfc_data_struct.h`, which `s5p_mfc_common.h` maps to 0x1120). A processor inside it runs
Samsung's firmware; the kernel hands it buffers. With this work it is a V4L2 stateful decoder, `/dev/videoN` named
`s5p-mfc-dec`, for H.264, HEVC (8 bit), VP8, VP9, MPEG-1/2/4, H.263 and VC-1, giving NV12M or NV21M. That is the
interface GStreamer's `v4l2h264dec` and FFmpeg's `h264_v4l2m2m` use.

Decoder only. The encoder needs buffer sizes nobody has compared for version 11 yet.

## The parts

| Part | File | What it does |
|---|---|---|
| Clocks from CMU_TOP | patch 0300 (clk) | Reads the dividers, opens and closes the two gates |
| Power domain | patch 0301 | `samsung,exynos7885-pd`: the vendor's power-down sequence |
| SysMMU | patch 0302 | A fault stops the codec, not the phone; the codec always gets its own address space |
| MFC driver | patches 0303-0306 | Fixes, version 11.2, interface, power-down while idle |
| Device tree | patch 0307 | Four nodes, all `disabled` |
| Clocks inside the block | `socs/exynos7885/drivers/cmu-mfcmscl` | Saves and restores its registers around every power-down |
| The switch | `socs/exynos7885/drivers/dt-switch` | `modprobe kite-dt-switch set=video` enables the nodes |

**Power.** The block (MFCMSCL: codec, scaler, JPEG) is one power domain. It is on only while a program has the decoder
open, or, with `idle_ms` set, only while there are frames to decode. Order when switching on: CMU_TOP clocks, power,
restore the block's clock controller, SysMMU, codec, firmware. Off is the reverse, and the codec first drops its clock
request (`MFC_OFF`), without which the PMU waits for ever for the clocks to stop.

If the boot loader leaves the block on, it has been on all the time until now. Enabling the domain then also saves
that. The log says which: `MFCMSCL: on at boot` or `off at boot`.

**Memory.** 8 MiB for firmware and contexts from the moment the driver is bound, plus the frames while playing.

## Why the earlier attempt failed
The port this repository grew from added the codec on 13 December 2026 (commit cea740a) and took it out three hours
later (92e6db4) without a reason. The logs are not published, so which fault it hit is unknown. Reading its patches
against Samsung's driver shows several, each enough on its own:

1. **The clock controller was not in the power domain.** It lies inside the block. The clock framework read its gates
   with the power off: the machine check it reports. "Always on" hid that, and cost the power.
2. **The bus clock could be off with the power on.** All registers of that clock controller hang on the MSCL clock from
   CMU_TOP. Nothing held that gate, so the kernel switched it off as unused at the end of boot.
3. **SysMMU page tables in the wrong place.** Version 7.2 reports a layout for virtual machines, but walks the table of
   the plain layout. For the sound DSP the port knew that (`samsung,sysmmu-no-vm`); for the codec the property was
   missing. The first firmware fetch would be a fault, and mainline answers a SysMMU fault with `panic()`.
4. **Gates by hand.** The vendor runs this block on hardware clock gating with Q-channels, and the PMU needs those
   channels to stop the clocks.
5. **The clock request was never dropped**, see "Power".
6. **Version 10 is not version 11.2.** Motion vector buffers are 512 bytes larger, among others (list in patch 0304).

Found in mainline's driver on the way and fixed (patches 0303, 0305): current GStreamer waits for the first
"source change" event, which this driver never sent, so playback would not begin; 1080p HEVC showed 8 extra lines;
a stream after a seek could end early; buffers queued before a sleep were never decoded after it; a failed power-on
unbalanced the clocks; answers for a closed stream crashed the kernel; sizes from the firmware were used unchecked.

## Where the values come from
Samsung's kernel for the SM-A530F, `exynos7885-dev/kernel_samsung_exynos7885`, branch `lineage-18.1`, 9260a1f:

- power: `drivers/soc/samsung/cal-if/exynos7885/pmucal_local_exynos7885.h` (`mfcmscl_on/save/off`),
  `pmucal_system_exynos7885.h` (`pmucal_lpm_init`), order in `pmucal_local.c`
- clocks: `cmucal-sfr.c`, `cmucal-node.c`, `cmucal-qch.c` there; `drivers/clk/samsung/clk-exynos7885.c`;
  `ra_req_enable_qch()` and `ra_set_div_mux()` in `cal-if/ra.c`
- codec: `drivers/media/platform/exynos/mfc/` (`s5p_mfc_regs_v10.h`, `s5p_mfc_inst.c`, `s5p_mfc_irq.c`,
  `s5p_mfc_reg.c`, `s5p_mfc_ctrl.c`, `s5p_mfc_macros.h`)
- addresses: `arch/arm64/boot/dts/exynos/exynos7885.dtsi`, `exynos7885-pm-domains.dtsi`

## Firmware
`mfc_fw.bin`, Samsung's, **never in this repository**. On the phone it is `firmware/mfc_fw.bin` on the `VENDOR`
partition (`/vendor/firmware/mfc_fw.bin` in Android). The driver asks for the same name in `/lib/firmware`; it must be
readable when a program first opens the decoder, not at boot. It must report version 0x1120, or the driver refuses it.

## Proven and not
- **Proven:** it compiles without a warning in these files, every option asked for is in the configuration, and the
  patches apply without fuzz (build [51630453546](https://github.com/iwankurnia/kite-os-phone/actions/runs/51630453546), 24 December 2026).
- **Only the phone can tell:** everything else. In particular:
  - whether the domain goes down and up with these sequences, and what the clock controller holds after that;
  - whether the firmware accepts all buffers being announced at once ("static"), as mainline does for versions 10 and
    12. Samsung's own driver only used the "dynamic" way with this firmware. Sign of trouble: header parsed, then no
    frame, or errors from the first frame;
  - that the clocks are as fast as we think ("Speed", below);
  - what it saves on the battery.

## Speed: will a film stutter for want of bus clock?
Not up to 1080p at 60 pictures a second, by the numbers. What Samsung asks for while decoding (`mfc_qos_table` in `exynos7885.dtsi`, the same in the
device tree of the stock kernel of March 2026), and what is there without anybody asking:

| Macroblocks a second | For example | Buses (INT) | Memory (MIF) | Here, screen on |
|---|---|---|---|---|
| up to 250,519 | 1080p30: 245,000 | 267 MHz | 420 MHz | 533 and at least 676 MHz |
| up to 511,481 | 1080p60: 490,000 | 333 MHz | 546 MHz | 533 and at least 676 MHz |
| more | 4K30: 972,000 | 533 MHz | 1352 MHz | 533, but memory only as processors and graphics chip ask |

`exynos7885-bus.c` leaves the INT domain at 533 MHz whenever the phone is awake, its highest level, and the display holds the memory at 676. So nothing is built for this.
Only a film larger than the screen could want more memory clock than it gets; for that the codec would ask for 1352 MHz on `mif_bus` as the display does (`decon_add_qos()`).
Step 9 below says whether it is needed: 4K is the thing to measure.

## Test plan on the phone
Do these in order over SSH with a second window on `dmesg -w`; stop at the first surprise. After a hang: hold Volume
down and Power for ten seconds. Nothing below changes the storage, so a restart puts everything back.

1. Firmware there? `ls -l /lib/firmware/mfc_fw.bin` (about 760 kB). Keep a copy of `dmesg` before: `dmesg > ~/before.txt; sync`
2. The switch, the first moment that can hang:
   ```
   sudo sh -c 'sync; modprobe kite-dt-switch set=video'; dmesg | tail -40
   ```
   Good: `MFCMSCL: on|off at boot`, a line with `option ... qch mfc ...` (write it down), the SysMMU's `hardware
   version: 7.2` and `VM register layout: no`, `decoder registered as /dev/videoN`.
3. Did the domain go down? `sudo cat /sys/kernel/debug/pm_genpd/pm_genpd_summary | grep -A6 MFCMSCL` should say `off-0`.
4. First start of the firmware. `D=$(grep -l s5p-mfc-dec /sys/class/video4linux/*/name | cut -d/ -f5); v4l2-ctl -d /dev/$D --list-formats-out`
   Good: `firmware <date>` in the log, no `SysMMU` fault, and step 3 again says `off-0` afterwards. Do it ten times.
5. Clocks while open: `v4l2-ctl -d /dev/$D --stream-mmap --stream-count=1 & sudo grep mfcmscl /sys/kernel/debug/clk/clk_summary`
6. Decode without a screen, small first (make the files with `ffmpeg -f lavfi -i testsrc2=s=640x360:r=30:d=10 -c:v libx264 a.mp4`):
   ```
   gst-launch-1.0 filesrc location=a.mp4 ! qtdemux ! h264parse ! v4l2h264dec ! fakesink sync=false
   ffmpeg -c:v h264_v4l2m2m -i a.mp4 -f null -
   ```
7. Are the pictures right? 
   ```
   ffmpeg -c:v h264_v4l2m2m -i a.mp4 -pix_fmt yuv420p -f framemd5 hw.md5
   ffmpeg -i a.mp4 -pix_fmt yuv420p -f framemd5 sw.md5
   diff hw.md5 sw.md5
   ```
   H.264, HEVC and VP9 decoders are exact: no differences are allowed.
8. The same with 1920x1080 at 30 and 60, HEVC (`h265parse ! v4l2h265dec`), VP9 (`v4l2vp9dec`), a 10-bit HEVC file
   (must be refused, not hang), and a damaged file: `ffmpeg -i a.mp4 -c copy -bsf:v h264_mp4toannexb a.h264; dd if=/dev/urandom of=a.h264 bs=1 seek=50000 count=2000 conv=notrunc`.
9. Speed: `time` step 6 with 1080p60, 10 s long. Longer than 10 s means the clocks need raising: report step 5.
10. Sleep: start a film, `sudo rtcwake -m freeze -s 20`, does it go on?
11. Power while paused: `echo 500 | sudo tee /sys/module/s5p_mfc/parameters/idle_ms`, play, pause, step 3 says `off-0`,
    play on. Then 50 times pause and play.
12. Battery: a 1080p film for 30 minutes at fixed brightness, flight mode, hardware against
    `GST_PLUGIN_FEATURE_RANK=v4l2h264dec:NONE`; read `/sys/class/power_supply/*/charge_now` before and after.

If something goes wrong: `echo 2 | sudo tee /sys/module/s5p_mfc/parameters/debug` says every command and answer.
A fault names an address: below 0x80000000 and close to a buffer means a size is wrong. To rule the SysMMU out, with
the driver unbound: `echo identity > /sys/kernel/iommu_groups/<n>/type`.

**When all is well:** in patch 0307 set the nodes to `okay` and drop `kite,switch`; set `idle_ms` in the image.

## Not done
Encoder, scaler and JPEG; HEVC 10 bit; more memory clock for films larger than 1080p60 ("Speed").
