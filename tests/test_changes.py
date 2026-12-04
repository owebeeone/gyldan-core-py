import threading

import pytest

from gyldan_core.changes import ChangeHandle, ChangeMonitor


def test_successful_observations_clear_errors_at_the_same_and_a_new_version():
    values = iter([1, 1, OSError("version unavailable"), 1,
                   OSError("version unavailable"), 2])

    def read_version():
        value = next(values)
        if isinstance(value, Exception):
            raise value
        return value

    monitor = ChangeMonitor(read_version, interval=3600)
    with ChangeHandle(monitor, "database", "handle") as changes:
        notices = []
        notify = changes._notify

        def record_notice():
            notices.append(None)
            notify()

        changes._notify = record_notice
        monitor.check()
        with pytest.raises(OSError, match="version unavailable"):
            changes.poll()
        monitor.check()
        assert monitor.latest == 1
        assert changes.poll() is None
        assert len(notices) == 2

        monitor.check()
        monitor.check()
        assert changes.poll().version == 2
        assert changes.poll() is None
        assert len(notices) == 4


def test_attachment_rolls_back_if_the_monitor_thread_cannot_start(monkeypatch):
    monitor = ChangeMonitor(lambda: 1, interval=3600)

    def unavailable(_thread):
        raise RuntimeError("thread unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", unavailable)
        with pytest.raises(RuntimeError, match="thread unavailable"):
            ChangeHandle(monitor, "database", "handle")
        assert not monitor._has_handles()
        assert monitor._thread is None
    with ChangeHandle(monitor, "database", "handle", include_initial=True) as changes:
        assert changes.poll().initial


def test_reopening_during_last_close_does_not_restart_the_retiring_worker(monkeypatch):
    monitor = ChangeMonitor(lambda: 1, interval=3600)
    first = ChangeHandle(monitor, "database", "handle")
    retiring = monitor._thread
    observe = monitor._observe
    worker_paused = threading.Event()
    resume_worker = threading.Event()
    joining = threading.Event()
    closed = threading.Event()

    def pause_worker(wakeup=None):
        if threading.current_thread() is retiring:
            worker_paused.set()
            assert resume_worker.wait(10)
        return observe(wakeup)

    def announce_join(timeout=None):
        joining.set()
        return threading.Thread.join(retiring, timeout)

    def close_first():
        first.close()
        closed.set()

    monkeypatch.setattr(monitor, "_observe", pause_worker)
    monkeypatch.setattr(retiring, "join", announce_join)
    closing = threading.Thread(target=close_first, daemon=True)
    try:
        monitor.wake()
        assert worker_paused.wait(10)
        closing.start()
        assert joining.wait(10)
        with ChangeHandle(monitor, "database", "handle") as second:
            assert monitor._thread is not retiring
            resume_worker.set()
            assert closed.wait(10)
            assert not retiring.is_alive()
            assert second.poll() is None
    finally:
        resume_worker.set()
        first.close()
        if closing.ident is not None:
            closing.join(10)
