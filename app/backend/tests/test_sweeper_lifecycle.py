"""The service must stop background work when its lifespan ends."""
import threading
from somnia import main


def test_sweeper_stops_without_an_extra_database_pass(monkeypatch):
    entered = threading.Event()
    calls = []

    def query(*_):
        calls.append(1)
        entered.set()
        return []

    monkeypatch.setattr(main.db, 'query_all', query)
    monkeypatch.setattr(main, 'SWEEP_INTERVAL', 60)
    stop = threading.Event()
    worker = main._sweeper(stop)
    assert entered.wait(2)
    stop.set()
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert calls == [1]
