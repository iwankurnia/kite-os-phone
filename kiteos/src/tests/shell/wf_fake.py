"""A stand-in for the compositor: one function CALL(method, data) behind all three ways of kiteshell.wf."""


def answer_with(monkeypatch, wf, call):
    def ask(method, data=None, timeout=2.0):
        return call(method, data)

    def order(method, data=None, then=None):
        try:
            answer = call(method, data)
        except wf.Error:
            answer = None
        if then is not None:
            then(answer)
        return True
    monkeypatch.setattr(wf, "call", call)
    monkeypatch.setattr(wf, "ask", ask)
    monkeypatch.setattr(wf, "order", order)
