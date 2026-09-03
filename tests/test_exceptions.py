"""Tests for seo_tool/exceptions.py — exception hierarchy and message formatting."""

import pytest

from seo_tool.exceptions import (
    APIError,
    BrainError,
    ConfigError,
    CrawlError,
    DataForSEOError,
    DatabaseError,
    GoogleSCError,
    PageSpeedError,
    RateLimitError,
    RobotsForbiddenError,
    SEOToolError,
    ToolExecutionError,
)


class TestSEOToolError:
    def test_basic_message(self):
        err = SEOToolError("something failed")
        assert str(err) == "something failed"

    def test_context_appended_to_str(self):
        err = SEOToolError("error", context={"domain": "example.com"})
        assert "domain=example.com" in str(err)

    def test_empty_context_not_appended(self):
        err = SEOToolError("clean error")
        assert "[" not in str(err)

    def test_context_stored_on_instance(self):
        err = SEOToolError("error", context={"key": "value"})
        assert err.context == {"key": "value"}

    def test_is_exception(self):
        err = SEOToolError("test")
        assert isinstance(err, Exception)


class TestAPIError:
    def test_inherits_from_seo_tool_error(self):
        err = APIError("API failed")
        assert isinstance(err, SEOToolError)

    def test_status_code_stored(self):
        err = APIError("Not found", status_code=404)
        assert err.status_code == 404

    def test_status_code_none_by_default(self):
        err = APIError("API error")
        assert err.status_code is None


class TestRateLimitError:
    def test_inherits_from_api_error(self):
        err = RateLimitError("DataForSEO")
        assert isinstance(err, APIError)

    def test_status_code_is_429(self):
        err = RateLimitError("DataForSEO")
        assert err.status_code == 429

    def test_message_includes_service_name(self):
        err = RateLimitError("DataForSEO")
        assert "DataForSEO" in str(err)

    def test_retry_after_stored(self):
        err = RateLimitError("DataForSEO", retry_after=30)
        assert err.retry_after == 30

    def test_retry_after_none_by_default(self):
        err = RateLimitError("DataForSEO")
        assert err.retry_after is None


class TestSpecificErrors:
    def test_config_error_is_seo_tool_error(self):
        assert isinstance(ConfigError("bad config"), SEOToolError)

    def test_dataforseo_error_is_api_error(self):
        assert isinstance(DataForSEOError("failed"), APIError)

    def test_pagespeed_error_is_api_error(self):
        assert isinstance(PageSpeedError("timeout"), APIError)

    def test_google_sc_error_is_api_error(self):
        assert isinstance(GoogleSCError("oauth failed"), APIError)

    def test_crawl_error_is_seo_tool_error(self):
        assert isinstance(CrawlError("crawl failed"), SEOToolError)

    def test_database_error_is_seo_tool_error(self):
        assert isinstance(DatabaseError("db failed"), SEOToolError)

    def test_brain_error_is_seo_tool_error(self):
        assert isinstance(BrainError("ai failed"), SEOToolError)

    def test_tool_execution_error_is_brain_error(self):
        err = ToolExecutionError("my_tool", "it broke")
        assert isinstance(err, BrainError)
        assert "my_tool" in str(err)
        assert "it broke" in str(err)


class TestRobotsForbiddenError:
    def test_inherits_from_crawl_error(self):
        err = RobotsForbiddenError("https://example.com/admin")
        assert isinstance(err, CrawlError)

    def test_url_in_message(self):
        url = "https://example.com/private"
        err = RobotsForbiddenError(url)
        assert url in str(err)

    def test_url_in_context(self):
        url = "https://example.com/private"
        err = RobotsForbiddenError(url)
        assert err.context.get("url") == url


class TestExceptionHierarchy:
    def test_can_catch_all_errors_as_seo_tool_error(self):
        errors = [
            ConfigError("cfg"),
            DataForSEOError("dfs"),
            PageSpeedError("ps"),
            RateLimitError("svc"),
            CrawlError("crawl"),
            DatabaseError("db"),
            ToolExecutionError("tool", "reason"),
        ]
        for err in errors:
            assert isinstance(err, SEOToolError), f"{type(err)} should be SEOToolError"

    def test_can_catch_api_errors_as_api_error(self):
        errors = [DataForSEOError("x"), PageSpeedError("x"), GoogleSCError("x"), RateLimitError("x")]
        for err in errors:
            assert isinstance(err, APIError), f"{type(err)} should be APIError"
