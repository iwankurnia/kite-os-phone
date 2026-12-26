"""kitemachines.registries: who is signed in where (never the password), signing out, the mirror."""
import base64
import json
import os
import stat

from kitemachines import engine, registries


def sign_in(tmp):
    os.environ["DOCKER_CONFIG"] = tmp
    path = os.path.join(tmp, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"auths": {"https://index.docker.io/v1/": {"auth": base64.b64encode(b"me:not-a-real:one").decode()},
                             "ghcr.io": {"auth": "%%%"}, "reg.example.org:5000": {}}, "currentContext": "x"}, f)
    return path


def test_logins_and_logout_keep_the_rest(tmp):
    before = os.environ.get("DOCKER_CONFIG")
    try:
        path = sign_in(tmp)
        assert registries.logins() == [("docker.io", "me"), ("ghcr.io", ""), ("reg.example.org:5000", "")]
        assert json.loads(base64.urlsafe_b64decode(engine.registry_auth("docker.io/me/app"))) == {
            "username": "me", "password": "not-a-real:one", "serveraddress": "docker.io"}
        assert json.loads(base64.urlsafe_b64decode(engine.registry_auth("quay.io/a/b"))) == {}
        registries.logout("docker.io")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        assert data["currentContext"] == "x" and set(data["auths"]) == {"ghcr.io", "reg.example.org:5000"}
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    finally:
        os.environ["DOCKER_CONFIG"] = before or ""


def test_mirror():
    assert registries.mirror() == ""
    assert registries.set_mirror(" https://mirror.gcr.io/ ") == "mirror.gcr.io" and registries.mirror() == "mirror.gcr.io"
    for bad in ('a.b"\nx', "http://a.b", "just-a-word", "a b.c", "a.b c"):
        try:
            registries.set_mirror(bad)
            raise AssertionError(bad)
        except ValueError as e:
            assert "mirror's address" in str(e)
    assert registries.mirror() == "mirror.gcr.io"
    assert registries.set_mirror("") == "" and registries.mirror() == "" and registries.set_mirror("") == ""
