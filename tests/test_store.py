import sqlite3

import pytest

from balatro_lab import store as s


def test_queue(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "HOME", tmp_path)
    s.init()
    s.init()
    low = s.submit(s.Spec())
    high = s.submit(s.Spec(priority=5, retries=0))
    s.submit(s.Spec(priority=5, after=high))
    assert s.claim()[0] == high
    s.recover()
    assert s.claim()[0] == low
    assert s.events(kind="blocked")
    s.recover()
    assert s.events(low)[0]["kind"] == "retry"
    s.cancel(low)
    assert not s.claim()
    with pytest.raises(sqlite3.IntegrityError), s.db() as c:
        c.execute("delete from events")
