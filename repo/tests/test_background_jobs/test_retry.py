"""Background job retry logic tests."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.background_jobs import _run_with_retry


def _run(coro):
    """Helper to run an async coroutine in tests."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class TestRetryLogic:
    def test_success_on_first_attempt(self):
        """Function succeeds on first try - no retries needed."""
        fn = MagicMock()
        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls:
            mock_session_cls.return_value = MagicMock()
            _run(_run_with_retry(fn, "test_job", max_retries=3))
        assert fn.call_count == 1

    def test_retries_on_failure(self):
        """Function fails twice then succeeds on third attempt."""
        call_count = {"n": 0}

        def flaky_fn(db):
            call_count["n"] += 1
            if call_count["n"] < 3:
                raise RuntimeError("simulated failure")

        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls, \
             patch("app.services.background_jobs.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            mock_session_cls.return_value = MagicMock()
            _run(_run_with_retry(flaky_fn, "flaky_job", max_retries=3))

        assert call_count["n"] == 3
        # Should have slept twice (after attempt 1 and 2)
        assert mock_sleep.call_count == 2

    def test_exhausts_retries(self):
        """Function fails all attempts - retries exhausted without raising."""
        fn = MagicMock(side_effect=RuntimeError("always fails"))
        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls, \
             patch("app.services.background_jobs.asyncio.sleep", new_callable=AsyncMock):
            mock_session_cls.return_value = MagicMock()
            # Should not raise - failures are logged but swallowed
            _run(_run_with_retry(fn, "always_fails", max_retries=3))
        assert fn.call_count == 3

    def test_exponential_backoff(self):
        """Backoff should be exponential: 1s, 2s, 4s..."""
        fn = MagicMock(side_effect=RuntimeError("fail"))
        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls, \
             patch("app.services.background_jobs.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            mock_session_cls.return_value = MagicMock()
            _run(_run_with_retry(fn, "backoff_test", max_retries=4))
        # After attempt 1: sleep(1), after 2: sleep(2), after 3: sleep(4)
        # After attempt 4 (last): no sleep
        assert mock_sleep.call_count == 3
        mock_sleep.assert_any_call(1)
        mock_sleep.assert_any_call(2)
        mock_sleep.assert_any_call(4)

    def test_single_retry_no_backoff_on_success(self):
        """With max_retries=1, success means no retries."""
        fn = MagicMock()
        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls:
            mock_session_cls.return_value = MagicMock()
            _run(_run_with_retry(fn, "single_try", max_retries=1))
        assert fn.call_count == 1

    def test_session_closed_after_each_attempt(self):
        """DB session should be closed after each attempt (success or failure)."""
        fn = MagicMock(side_effect=[RuntimeError("fail"), None])
        mock_sessions = [MagicMock(), MagicMock()]

        with patch("app.services.background_jobs.SessionLocal", side_effect=mock_sessions), \
             patch("app.services.background_jobs.asyncio.sleep", new_callable=AsyncMock):
            _run(_run_with_retry(fn, "close_test", max_retries=2))

        mock_sessions[0].close.assert_called_once()
        mock_sessions[1].close.assert_called_once()

    def test_uses_asyncio_sleep_not_blocking(self):
        """Verify the retry helper uses asyncio.sleep (non-blocking)."""
        fn = MagicMock(side_effect=RuntimeError("fail"))
        with patch("app.services.background_jobs.SessionLocal") as mock_session_cls, \
             patch("app.services.background_jobs.asyncio.sleep", new_callable=AsyncMock) as mock_async_sleep:
            mock_session_cls.return_value = MagicMock()
            _run(_run_with_retry(fn, "async_test", max_retries=2))
        # asyncio.sleep was called (not time.sleep)
        assert mock_async_sleep.call_count == 1
        mock_async_sleep.assert_called_with(1)
