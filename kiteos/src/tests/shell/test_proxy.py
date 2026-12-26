"""One proxy for apps, Terminal and root's programs (ui/kiteproxy.py, kite-proxy, kite-update, kite-storage)."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "packages/kite-shell/usr/lib/kite/ui"))
import kiteproxy  # noqa: E402

TOOL = os.path.join(REPO, "packages/kite-system/usr/sbin/kite-proxy")


def program(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


class Settings(dict):
    def get_string(self, key):
        return self.get(key, "")

    def get_int(self, key):
        return self.get(key, 0)

    def get_strv(self, key):
        return self.get(key, [])

    def get_child(self, key):
        return Settings(self.get(key, {}))


def test_what_a_terminal_gets():
    office = {"host": "proxy.example.com", "port": 8080}
    assert kiteproxy.env(Settings(mode="none", http=office)) == {} == kiteproxy.env(Settings(mode="auto", http=office))
    assert kiteproxy.env(Settings(mode="manual")) == {}
    found = kiteproxy.env(Settings({"mode": "manual", "http": office, "ignore-hosts": ["localhost", "*.example.com", " "]}))
    assert found == {"http_proxy": "http://proxy.example.com:8080", "https_proxy": "http://proxy.example.com:8080", "no_proxy": "localhost,.example.com"}
    assert kiteproxy.url(Settings(mode="manual", http=office, https={"host": "fe80::1", "port": 1})) == "http://[fe80::1]:1"


def tool(etc, *args):
    done = subprocess.run([sys.executable, "-B", TOOL, *args], env=dict(os.environ, KITE_ETC=str(etc)), capture_output=True, text=True)
    return done.returncode


def test_what_root_gets(tmp_path, monkeypatch):
    assert tool(tmp_path, "set", "http://proxy.example.com:3128", "--not", "localhost,.example.com,10.0.0.0/8,intranet") == 0
    kept, apt = tmp_path / "kite/proxy", tmp_path / "apt/apt.conf.d/62kite-proxy"
    assert 'Acquire::https::Proxy "http://proxy.example.com:3128";' in apt.read_text() and 'Proxy::intranet "DIRECT";' in apt.read_text()
    assert "10.0.0.0" not in apt.read_text() and oct(kept.stat().st_mode & 0o777) == "0o644"
    for name in ("http_proxy", "https_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    program(os.path.join(REPO, "packages/kite-system/usr/bin/kite-update"), "ku").use_proxy(str(kept))
    assert os.environ["https_proxy"] == "http://proxy.example.com:3128" and os.environ["no_proxy"] == "localhost,.example.com,10.0.0.0/8,intranet"
    env = {"PATH": os.environ["PATH"], "KITE_PROXY_FILE": str(kept), "KITE_STORAGE_CONF": "/nonexistent"}
    said = subprocess.run(["bash", "-c", '. "$1"; echo "$http_proxy $no_proxy"', "x", os.path.join(REPO, "packages/kite-storage/usr/sbin/kite-storage")],
                          env=env, capture_output=True, text=True).stdout
    assert said.strip() == "http://proxy.example.com:3128 localhost,.example.com,10.0.0.0/8,intranet"
    assert tool(tmp_path, "off") == 0 == tool(tmp_path, "off") and not kept.exists() and not apt.exists()


@pytest.mark.parametrize("url", ["", "proxy:80", "http://a b:80", 'http://x";:80', "http://x:0", "http://x:99999", "http://x:80/\nAcquire", "http://user:pw@x:80",
                                 "https://x:80", "http://-x:80"])
def test_nothing_else_gets_into_apts_settings(tmp_path, url):
    assert tool(tmp_path, "set", url) != 0
    assert not (tmp_path / "apt").exists()


def test_strange_exceptions_are_left_out(tmp_path):
    assert tool(tmp_path, "set", "http://x:80", "--not", 'a";x,good.example.com,$(id),b\nc') == 0
    both = (tmp_path / "apt/apt.conf.d/62kite-proxy").read_text() + (tmp_path / "kite/proxy").read_text()
    assert "good.example.com" in both and "$(" not in both and '";x' not in both and "b\nc" not in both


def test_the_session_is_gnomes_too():
    with open(os.path.join(REPO, "packages/kite-shell/usr/lib/kite/shell/kite-session"), encoding="utf-8") as f:
        assert "\nexport XDG_CURRENT_DESKTOP=KiteOS:GNOME\n" in f.read()
