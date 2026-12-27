"""kite-machines-power: which containers Battery saver stops."""
import importlib.machinery
import importlib.util
import os

from kitemachines import engine

LIB = os.path.dirname(os.path.dirname(engine.__file__))


def test_battery_saver_leaves_alone_what_would_not_come_back():
    loader = importlib.machinery.SourceFileLoader("kite_machines_power", os.path.join(LIB, "kite-machines-power"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("kite_machines_power", loader))
    loader.exec_module(module)
    stopped = []

    class Client:
        def containers(self, all=True):                     # noqa: A002
            return [{"Id": "web", "State": "running"}, {"Id": "job", "State": "running"}, {"Id": "nap", "State": "paused"}]

        def container(self, ident):
            return {"HostConfig": {"AutoRemove": ident == "job"}}

        def stop(self, ident):
            stopped.append(ident)
    before, engine.connect = engine.connect, lambda _name: Client()
    try:
        assert module.stop_containers() == ["web"] == stopped
    finally:
        engine.connect = before
