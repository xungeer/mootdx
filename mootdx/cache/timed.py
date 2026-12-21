import functools
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, TypeVar

from .compat import ParamSpec

P = ParamSpec('P')
T = TypeVar('T')


def lru_cache(seconds: Optional[int] = None, maxsize: Optional[int] = None, typed: bool = True):
    """使用标准 LRU 缓存，整个缓存共用过期时间。seconds 为零或 None 时不设时限。"""

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        cached = functools.lru_cache(maxsize=maxsize, typed=typed)(func)
        if not seconds:
            return cached

        lifetime = timedelta(seconds=seconds)
        expiration = datetime.now(timezone.utc) + lifetime

        @functools.wraps(func)
        def retrieve_cache(*args: P.args, **kwargs: P.kwargs) -> T:
            nonlocal expiration
            now = datetime.now(timezone.utc)
            if now >= expiration:
                cached.cache_clear()
                expiration = now + lifetime
            return cached(*args, **kwargs)

        return retrieve_cache

    return decorator
