import ctypes as C, os, sys
node = sys.argv[1]
fd = os.open(node, os.O_RDWR | os.O_CLOEXEC)
gbm, egl, gl = C.CDLL("libgbm.so.1"), C.CDLL("libEGL.so.1"), C.CDLL("libGLESv2.so.2")
gbm.gbm_create_device.restype = C.c_void_p
gbm.gbm_device_get_backend_name.restype = C.c_char_p; gbm.gbm_device_get_backend_name.argtypes = [C.c_void_p]
d = gbm.gbm_create_device(fd); print("gbm", bool(d), d and gbm.gbm_device_get_backend_name(d))
egl.eglGetPlatformDisplay.restype = C.c_void_p; egl.eglGetPlatformDisplay.argtypes = [C.c_int, C.c_void_p, C.c_void_p]
dpy = egl.eglGetPlatformDisplay(0x31D7, d, None)
a, b = C.c_int(), C.c_int()
egl.eglInitialize.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
ok = egl.eglInitialize(dpy, C.byref(a), C.byref(b)); print("init", ok)
if ok:
    egl.eglBindAPI(0x30A0); cfg = C.c_void_p()
    egl.eglCreateContext.restype = C.c_void_p; egl.eglCreateContext.argtypes = [C.c_void_p] * 4
    ctx = egl.eglCreateContext(dpy, None, None, C.cast((C.c_int * 3)(0x3098, 2, 0x3038), C.c_void_p))
    egl.eglMakeCurrent.argtypes = [C.c_void_p] * 4; print("ctx", bool(ctx), egl.eglMakeCurrent(dpy, None, None, ctx))
    gl.glGetString.restype = C.c_char_p; print("RENDERER", gl.glGetString(0x1F01))
