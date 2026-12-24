from unittest.mock import Mock

import pytest

from apps.backend.app.routers import worker


@pytest.fixture
def cycle(monkeypatch):
    cycle = Mock()
    monkeypatch.setattr(worker, "_get_cycle", lambda: cycle)
    monkeypatch.setattr(worker, "_last_started_at", float("-inf"))
    return cycle


def test_run_executes_at_most_one_cycle_per_interval(client, cycle, monkeypatch):
    clock = Mock(return_value=1000.0)
    monkeypatch.setattr(worker.time, "monotonic", clock)

    assert client.post("/worker/run").json() == {"accepted": True}
    assert client.post("/worker/run").json() == {"accepted": False}
    assert cycle.run.call_count == 1

    clock.return_value += worker.MIN_SECONDS_BETWEEN_CYCLES
    assert client.post("/worker/run").json() == {"accepted": True}
    assert cycle.run.call_count == 2


def test_run_skips_when_a_cycle_is_still_running(client, cycle):
    with worker._cycle_lock:
        assert client.post("/worker/run").status_code == 202

    cycle.run.assert_not_called()


def test_cors_allows_every_configured_origin(client):
    response = client.get("/health", headers={"Origin": "https://ikaros.example"})

    assert (
        response.headers["access-control-allow-origin"] == "https://ikaros.example"
    )
