# Video: lessons for the desktop

From the video track, 24 December 2026. Checked against kite-os 96f97e38 and GStreamer 1.26.2 on a test laptop with
Intel graphics. Already good there and left out: VA-API decoding in Brave, Video and KiteOS Phone, hardware encoding in
the screen recorder, casting and Camera. No lesson on location: nothing in KiteOS needs more than the time zone today.

## 1. Video and Camera: hand the picture to the compositor instead of copying it
- **What.** A decoded frame stays on the graphics chip and goes to the compositor as it is. Today GTK's drawing area
  copies every frame first. Longer battery life while watching films, smoother 4K, a cooler laptop.
- **Evidence.** Measured, but in another KiteOS app: `packages/kite-phone/usr/lib/kite/phone/kitephone/client/video.py`
  notes 2.8 % of a core at 30 pictures a second with `waylandsink`, against 13 % with GTK 3's own GL area. For Video
  and Camera the gain is expected, not measured.
- **In kite-os today.** `make_sink()` in `kite-video` and the same in `kite-camera` take `gtkglsink` inside
  `glsinkbin`, the slower way; `gtksink` without GL.
- **Change.** kite-shell, medium. GStreamer has a ready-made one for GTK 3, `gtkwaylandsink`, in the plug-ins package
  KiteOS already installs: it is present on the test laptop and takes DMABuf pictures. Or reuse kite-phone's code. Keep
  `gtkglsink` as the fallback. What can go wrong: the picture is a surface of its own, so subtitles and controls that
  lie over it, rounded corners, mirroring in Camera, and window previews need care. kite-phone met those, and a window
  that froze when covered, and solved them. An opaque full-screen picture may even skip the compositor's drawing.
- **How to check it.** The same 1080p60 film, windowed and full screen, before and after: processor time of `kite-video`
  and `wayfire` (`pidstat 5`), `intel_gpu_top` or `radeontop`, and the battery's power draw over 15 minutes.

## 2. Camera: decode the camera's JPEG pictures on the graphics chip
- **What.** Above about 480p nearly every laptop camera sends each picture as a JPEG. Unpacking 30 a second in Full HD
  costs the processor as long as Camera is open; the graphics chip has a unit for it.
- **Evidence.** Expected. `vajpegdec` is registered on the test laptop, so its driver offers it.
- **In kite-os today.** `_build_pipeline()` in `kite-camera` always takes `jpegdec`, the software one. `docs/CAMERA.md`
  already lists the idea as open.
- **Change.** kite-shell, small: use `vajpegdec` when it exists and starts, `jpegdec` otherwise and after an error,
  as `hw_failed` does for the encoder. Best together with lesson 1: alone, taking the picture back from the chip for
  photos and filters eats part of the gain. Some cameras send slightly broken JPEGs that only the software forgives.
- **How to check it.** Processor time of `kite-camera` with the preview on at 1080p30, before and after; photos and
  recordings must look the same; try two or three different cameras.
