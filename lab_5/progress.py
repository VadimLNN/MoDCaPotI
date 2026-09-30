"""Вывод в терминал или в журнал текущего веб-задания без перехвата чужих потоков."""
import builtins
from contextlib import contextmanager
from contextvars import ContextVar

_sink = ContextVar('progress_sink', default=None)


def report(*args, **kwargs):
    sink = _sink.get()
    if sink is None:
        builtins.print(*args, **kwargs)
    else:
        sink(kwargs.get('sep', ' ').join(map(str, args)))


@contextmanager
def capture(sink):
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)
