from types import SimpleNamespace as NS

import pytest
from google.genai import errors

from app import config, gemma_client


def chunk(text, thought=False):
    return NS(candidates=[NS(content=NS(parts=[NS(text=text, thought=thought)]))])


@pytest.fixture
def gemma(monkeypatch, tmp_path):
    """A fake API: each entry of `replies` is a list of chunks, or of errors to raise."""
    replies = []

    def stream(model, contents, config):
        for item in replies.pop(0):
            if isinstance(item, Exception):
                raise item
            yield item

    monkeypatch.setattr(gemma_client, "_client", NS(models=NS(generate_content_stream=stream)))
    monkeypatch.setattr(gemma_client, "_extras_on", True)
    monkeypatch.setattr(gemma_client, "prepare_image", lambda data: b"png")
    monkeypatch.setattr(gemma_client.time, "sleep", lambda s: None)
    monkeypatch.setattr(config, "LOG_DIR", tmp_path)
    return replies


def read(updates):
    return gemma_client.extract(b"img", use_cache=False, on_update=lambda step, text: updates.append((step, text)))


def test_streamed_chunks_are_joined_and_reported(gemma):
    gemma.append([chunk("Look. ", thought=True), chunk("Done.", thought=True), chunk('{"summary"'), chunk(': "ok"}')])
    updates = []
    assert read(updates).summary == "ok"  # thoughts are not part of the answer
    assert updates == [("sending", ""), ("thinking", "Look. "), ("thinking", "Look. Done."),
                       ("writing", '{"summary"'), ("writing", '{"summary": "ok"}')]


def test_busy_server_mid_reply_starts_again(gemma):
    busy = errors.ServerError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
    gemma += [[chunk('{"summary": "ha'), busy], [chunk('{"summary": "ok"}')]]
    updates = []
    assert read(updates).summary == "ok"
    assert ("busy", "5") in updates


def test_refused_options_are_switched_off(gemma):
    refused = errors.ClientError(400, {"error": {"message": "no", "status": "INVALID_ARGUMENT"}})
    gemma += [[refused], [chunk("{}")]]
    read([])
    assert gemma_client._extras_on is False


def test_empty_chunks_are_ignored(gemma):
    gemma.append([NS(candidates=None), NS(candidates=[NS(content=None)]), NS(candidates=[NS(content=NS(parts=None))]), chunk("{}")])
    assert read([]).walls == []


def limit(quota, delay):
    return errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED", "details": [
        {"violations": [{"quotaId": quota}]}, {"retryDelay": delay}]}})


def test_rate_limit_waits_as_long_as_asked(gemma):
    gemma += [[limit("RequestsPerMinute", "21.4s")], [chunk('{"summary": "ok"}')]]
    updates = []
    assert read(updates).summary == "ok"
    assert ("limit", "22") in updates


def test_daily_limit_is_not_retried(gemma):
    gemma.append([limit("GenerateRequestsPerDayPerProject", "30s")])
    with pytest.raises(errors.ClientError):
        read([])
