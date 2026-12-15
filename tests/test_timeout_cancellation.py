import threading
import time

import pytest

import patch_llm_retry
from run_full_crdf import run_text_pipeline_direct


def test_cancel_event_stops_pipeline_before_phase_1():
    ev = threading.Event()
    ev.set()
    rep, raw, err = run_text_pipeline_direct("The Eiffel Tower is in Paris.", "sess-1", cancel_event=ev)
    assert rep is None
    assert raw is None
    assert "Cancelled" in (err or "")


def test_cancellable_sleep_aborts_promptly_when_event_set():
    ev = threading.Event()
    patch_llm_retry.set_cancel_event(ev)
    try:
        timer = threading.Timer(0.1, ev.set)
        timer.start()
        t0 = time.perf_counter()
        with pytest.raises(patch_llm_retry.PipelineCancelledError):
            patch_llm_retry._cancellable_sleep(30.0)
        elapsed = time.perf_counter() - t0
        assert elapsed < 2.0
    finally:
        patch_llm_retry.set_cancel_event(None)
