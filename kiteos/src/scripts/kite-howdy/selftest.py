#!/usr/bin/python3
"""Are the libraries that were just built able to do what Howdy asks of them?

  selftest.py DIST_PACKAGES CV2_DIR MODELS_DIR PICTURE

Loads the built dlib from DIST_PACKAGES and the built cv2 from CV2_DIR (not
the system's), checks that cv2 has every cv2.<name> that Howdy's code in
CV2_DIR uses (so a Howdy that needs more of OpenCV stops the build, not a
sign-in), reads PICTURE through cv2 (directly, as an image sequence and as
an MJPEG video, the way Howdy reads camera frames) and runs Howdy's own
steps on the frames (compare.py: find the faces, find the eyes and nose,
turn each face into 128 numbers). scripts/build-howdy.sh runs it before it
makes the package, so a build that cannot recognise a face never reaches an
ISO; no camera is needed. Prints one line and exits 0 when all is well.
"""
import glob
import os
import re
import sys
import tempfile


def fail(text):
    print("selftest: " + text)
    return 1


def built_here(module, where):
    return os.path.realpath(module.__file__).startswith(os.path.realpath(where) + os.sep)


def howdy_names(howdy):
    """Every cv2.<name> in Howdy's Python files."""
    names = set()
    for path in glob.glob(os.path.join(howdy, "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as f:
            names.update(re.findall(r"\bcv2\.([A-Za-z_][A-Za-z0-9_]*)", f.read()))
    return sorted(names)


def frames(cv2, picture):
    """The picture as Howdy's recorders would hand it over, three ways."""
    image = cv2.imread(picture)
    if image is None:
        return None, "cv2 could not read %s" % picture
    out = [("imread", image)]
    tmp = tempfile.mkdtemp()
    for i in range(3):
        cv2.imwrite(os.path.join(tmp, "frame%02d.png" % i), image)
    seq = cv2.VideoCapture(os.path.join(tmp, "frame%02d.png"), cv2.CAP_IMAGES)
    ok, frame = seq.read()
    if not ok:
        return None, "VideoCapture could not read an image sequence"
    out.append(("image sequence", frame))
    avi = os.path.join(tmp, "film.avi")
    h, w = image.shape[:2]
    writer = cv2.VideoWriter(avi, cv2.CAP_OPENCV_MJPEG, cv2.VideoWriter_fourcc(*"MJPG"), 10, (w, h))
    for _ in range(3):
        writer.write(image)
    writer.release()
    film = cv2.VideoCapture(avi, cv2.CAP_OPENCV_MJPEG)
    film.set(cv2.CAP_PROP_FRAME_WIDTH, w)          # Howdy's recorder sets these; they must not throw
    ok, frame = film.read()
    if not ok:
        return None, "VideoCapture could not read an MJPEG film"
    out.append(("MJPEG film", frame))
    for f in glob.glob(os.path.join(tmp, "*")):
        os.remove(f)
    os.rmdir(tmp)
    return out, None


def main(dist, cv2_dir, models, picture):
    sys.path.insert(0, cv2_dir)
    sys.path.insert(0, dist)
    import dlib
    import cv2
    if not built_here(dlib, dist):
        return fail("dlib came from %s, not from the build" % dlib.__file__)
    if not built_here(cv2, cv2_dir):
        return fail("cv2 came from %s, not from the build" % cv2.__file__)
    missing = [n for n in howdy_names(cv2_dir) if not hasattr(cv2, n)]
    if missing:
        return fail("Howdy uses cv2 names the small OpenCV lacks: %s" % ", ".join(missing))
    backends = [cv2.videoio_registry.getBackendName(b) for b in cv2.videoio_registry.getCameraBackends()]
    if backends != ["V4L2"]:
        return fail("cv2 must open cameras through V4L2 and nothing else (it has: %s)" % backends)
    found, why = frames(cv2, picture)
    if why:
        return fail(why)

    detector = dlib.get_frontal_face_detector()
    pose = dlib.shape_predictor(os.path.join(models, "shape_predictor_5_face_landmarks.dat"))
    encoder = dlib.face_recognition_model_v1(os.path.join(models, "dlib_face_recognition_resnet_model_v1.dat"))
    # the detector Howdy uses with "use_cnn = true": it only has to load
    dlib.cnn_face_detection_model_v1(os.path.join(models, "mmod_human_face_detector.dat"))
    counts = {}
    for how, frame in found:
        # as compare.py: a grey frame for finding faces, the colour one for the numbers
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        faces = detector(grey, 1)
        counts[how] = len(faces)
        if len(faces) < 2:
            return fail("%d faces found in the %s frame, at least 2 expected" % (len(faces), how))
        if how != "imread":
            continue
        codes = [encoder.compute_face_descriptor(rgb, pose(rgb, face), 1) for face in faces]
        if any(len(code) != 128 for code in codes):
            return fail("a face did not become 128 numbers")

        def apart(a, b):
            return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5
        again = encoder.compute_face_descriptor(rgb, pose(rgb, faces[0]), 1)
        if apart(codes[0], again) > 0.01:
            return fail("the same face gave two different answers")
        if apart(codes[0], codes[1]) < 0.1:
            return fail("two different faces gave the same answer")
        distance = apart(codes[0], codes[1])
    print("selftest: dlib %s, cv2 %s with all %d names Howdy uses, V4L2 there; faces %s; 128 numbers each, two faces %.2f apart"
          % (dlib.__version__, cv2.__version__, len(howdy_names(cv2_dir)),
             ", ".join("%d (%s)" % (n, how) for how, n in counts.items()), distance))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:]))
