from datetime import datetime, timezone
from unittest.mock import Mock

from mootdx.cache import timed


def test_cache_refreshes_all_keys_at_expiration(monkeypatch):
    clock = Mock()
    monkeypatch.setattr(timed, 'datetime', clock)
    clock.now.return_value = datetime.fromtimestamp(10, timezone.utc)
    calls = []

    @timed.lru_cache(seconds=2)
    def fetch(key):
        calls.append(key)
        return len(calls)

    assert (fetch('a'), fetch('b'), fetch('a')) == (1, 2, 1)
    clock.now.return_value = datetime.fromtimestamp(12, timezone.utc)
    assert (fetch('a'), fetch('b'), fetch('a')) == (3, 4, 3)
    assert calls == ['a', 'b', 'a', 'b']
