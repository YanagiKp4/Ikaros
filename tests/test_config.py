import os
import subprocess
import sys
from pathlib import Path

import pytest

from apps.backend.app.core import config


@pytest.mark.parametrize(
    "raw_value",
    ["nan", "inf", "+inf", "-inf", "0", "-1", "not-a-number"],
)
def test_positive_float_rejects_invalid_values(monkeypatch, raw_value):
    monkeypatch.setenv("TEST_INTERVAL", raw_value)

    with pytest.raises(RuntimeError, match="TEST_INTERVAL must be a positive number"):
        config._positive_float("TEST_INTERVAL", "10")


def test_retry_configuration_defaults_are_correct():
    assert config.REMINDER_MAX_RETRIES == 3
    assert config.REMINDER_RETRY_BASE_DELAY_SECONDS == 30
    assert config.REMINDER_RETRY_MAX_DELAY_SECONDS == 300
    assert config.REMINDER_RETRY_JITTER_RATIO == 0.20


@pytest.mark.parametrize("raw_value", ["0", "1", "3", "10"])
def test_nonnegative_int_accepts_valid_values(monkeypatch, raw_value):
    monkeypatch.setenv("TEST_RETRIES", raw_value)

    assert config._nonnegative_int("TEST_RETRIES", "3") == int(raw_value)


def test_nonnegative_int_rejects_negative_values(monkeypatch):
    monkeypatch.setenv("TEST_RETRIES", "-1")

    with pytest.raises(
        RuntimeError,
        match="TEST_RETRIES must be a non-negative integer",
    ):
        config._nonnegative_int("TEST_RETRIES", "3")


@pytest.mark.parametrize("raw_value", ["0", "0.2", "1"])
def test_bounded_float_accepts_values_in_range(monkeypatch, raw_value):
    monkeypatch.setenv("TEST_JITTER", raw_value)

    assert config._bounded_float("TEST_JITTER", "0.2", 0, 1) == float(
        raw_value
    )


@pytest.mark.parametrize("raw_value", ["-0.1", "1.1", "nan", "inf"])
def test_bounded_float_rejects_values_outside_range(monkeypatch, raw_value):
    monkeypatch.setenv("TEST_JITTER", raw_value)

    with pytest.raises(
        RuntimeError,
        match="TEST_JITTER must be between 0 and 1",
    ):
        config._bounded_float("TEST_JITTER", "0.2", 0, 1)


def test_retry_delay_bounds_allow_equal_values():
    config._validate_retry_delay_bounds(30, 30)


@pytest.mark.parametrize("raw_value", ["0", "-1", "not-an-integer"])
def test_positive_int_rejects_invalid_retry_delays(monkeypatch, raw_value):
    monkeypatch.setenv("TEST_DELAY", raw_value)

    with pytest.raises(
        RuntimeError,
        match="TEST_DELAY must be a positive integer",
    ):
        config._positive_int("TEST_DELAY", "30")


def test_retry_delay_bounds_reject_max_below_base():
    with pytest.raises(
        RuntimeError,
        match=(
            "REMINDER_RETRY_MAX_DELAY_SECONDS must be greater than or "
            "equal to REMINDER_RETRY_BASE_DELAY_SECONDS"
        ),
    ):
        config._validate_retry_delay_bounds(31, 30)


def test_api_config_imports_without_worker_key():
    project_root = Path(__file__).resolve().parents[1]
    script = """
import os
from unittest.mock import patch

os.environ["SUPABASE_URL"] = "https://test.supabase.local"
os.environ["SUPABASE_PUBLIC_KEY"] = "test-public-key"
os.environ.pop("SUPABASE_WORKER_KEY", None)

with patch("dotenv.load_dotenv", return_value=False):
    from apps.backend.app.main import app

assert app.title == "IKAROS API"
"""

    environment = os.environ.copy()
    environment.pop("SUPABASE_WORKER_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
