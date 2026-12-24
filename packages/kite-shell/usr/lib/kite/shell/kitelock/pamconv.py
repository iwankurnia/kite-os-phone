"""A PAM sign-in with a conversation of our own (ctypes over libpam).

The lock screen uses it for a finger or a face (service kite-lock-signin):
the modules' messages ("Place your finger on the reader") come to
on_message(kind, text) as they happen, while PAM waits for the reader or the
camera, so the screen can show them. A question (a password prompt) is
answered by answer(text, secret) when one is given, and refused when not:
this path never hands PAM a password.

  ok, code = authenticate("kite-lock-signin", "anna", on_message)

It blocks until PAM is done (ctypes lets other threads run meanwhile), so
it is called from a worker thread. `confdir` (Linux-PAM 1.4 and later)
reads the service from another folder than /etc/pam.d: for tests.
"""
import ctypes
import ctypes.util
from ctypes import CFUNCTYPE, POINTER, Structure, byref, c_char_p, c_int, c_size_t, c_void_p, cast, sizeof

PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON, PAM_ERROR_MSG, PAM_TEXT_INFO = 1, 2, 3, 4
PAM_SUCCESS, PAM_BUF_ERR, PAM_CONV_ERR, PAM_NEW_AUTHTOK_REQD, PAM_AUTH_ERR = 0, 5, 19, 12, 7


class PamMessage(Structure):
    _fields_ = [("msg_style", c_int), ("msg", c_char_p)]


class PamResponse(Structure):
    _fields_ = [("resp", c_void_p), ("resp_retcode", c_int)]


CONV_FUNC = CFUNCTYPE(c_int, c_int, POINTER(POINTER(PamMessage)), POINTER(POINTER(PamResponse)), c_void_p)


class PamConv(Structure):
    _fields_ = [("conv", CONV_FUNC), ("appdata_ptr", c_void_p)]


_libs = {}


def _load():
    if not _libs:
        pam = ctypes.CDLL(ctypes.util.find_library("pam") or "libpam.so.0")
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        libc.calloc.restype, libc.calloc.argtypes = c_void_p, [c_size_t, c_size_t]
        libc.strdup.restype, libc.strdup.argtypes = c_void_p, [c_char_p]
        libc.free.restype, libc.free.argtypes = None, [c_void_p]
        pam.pam_start.restype = c_int
        pam.pam_start.argtypes = [c_char_p, c_char_p, POINTER(PamConv), POINTER(c_void_p)]
        if hasattr(pam, "pam_start_confdir"):
            pam.pam_start_confdir.restype = c_int
            pam.pam_start_confdir.argtypes = [c_char_p, c_char_p, POINTER(PamConv), c_char_p, POINTER(c_void_p)]
        for name in ("pam_authenticate", "pam_acct_mgmt", "pam_end"):
            getattr(pam, name).restype = c_int
            getattr(pam, name).argtypes = [c_void_p, c_int]
        _libs.update(pam=pam, libc=libc)
    return _libs["pam"], _libs["libc"]


def authenticate(service, user, on_message=None, answer=None, confdir=None):
    """(True, PAM_SUCCESS) when PAM lets USER in through SERVICE and the
    account may be used; else (False, PAM's code). Never raises for what
    PAM says; a missing libpam is (False, PAM_CONV_ERR)."""
    try:
        pam, libc = _load()
    except OSError:
        return False, PAM_CONV_ERR

    def conversation(count, messages, responses, _data):
        array = libc.calloc(count, sizeof(PamResponse))
        if not array:
            return PAM_BUF_ERR
        replies = cast(array, POINTER(PamResponse))
        for i in range(count):
            message = messages[i].contents
            text = (message.msg or b"").decode("utf-8", "replace")
            if message.msg_style in (PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON):
                reply = None
                if answer is not None:
                    try:
                        reply = answer(text, message.msg_style == PAM_PROMPT_ECHO_OFF)
                    except Exception:   # a broken answer refuses, never lets in
                        reply = None
                if reply is None:
                    for j in range(i):
                        if replies[j].resp:
                            libc.free(replies[j].resp)
                    libc.free(array)
                    return PAM_CONV_ERR
                replies[i].resp = libc.strdup(reply.encode("utf-8"))
            elif on_message is not None:
                try:
                    on_message("error" if message.msg_style == PAM_ERROR_MSG else "info", text)
                except Exception:
                    pass
        responses[0] = replies
        return PAM_SUCCESS

    callback = CONV_FUNC(conversation)      # kept alive for the whole call
    conv = PamConv(callback, None)
    handle = c_void_p()
    if confdir and hasattr(pam, "pam_start_confdir"):
        code = pam.pam_start_confdir(service.encode(), user.encode(), byref(conv), confdir.encode(), byref(handle))
    else:
        code = pam.pam_start(service.encode(), user.encode(), byref(conv), byref(handle))
    if code != PAM_SUCCESS:
        return False, code
    code = pam.pam_authenticate(handle, 0)
    if code == PAM_SUCCESS:
        account = pam.pam_acct_mgmt(handle, 0)
        if account not in (PAM_SUCCESS, PAM_NEW_AUTHTOK_REQD):
            code = account
    pam.pam_end(handle, code)
    return code == PAM_SUCCESS, code
