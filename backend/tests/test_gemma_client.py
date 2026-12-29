import asyncio
import threading
import time
from types import SimpleNamespace as NS

import pytest
from google.genai import errors

from app import agent, config, gemma_client


def chunk(text, thought=False):
    return NS(candidates=[NS(content=NS(parts=[NS(text=text, thought=thought)]))])


@pytest.fixture
def gemma(monkeypatch, tmp_path):
    """A fake API: each entry of `replies` is a list of chunks, of errors to raise, or of seconds to stay silent."""
    replies = []

    async def stream(model, contents, config):
        async def chunks(items):
            for item in items:
                if isinstance(item, Exception):
                    raise item
                if isinstance(item, (int, float)):
                    await asyncio.sleep(item)
                    continue
                yield item
        return chunks(replies.pop(0))

    monkeypatch.setattr(gemma_client, "_client", NS(aio=NS(models=NS(generate_content_stream=stream))))
    monkeypatch.setattr(gemma_client, "_extras_on", True)
    monkeypatch.setattr(gemma_client, "prepare_image", lambda data: b"png")
    monkeypatch.setattr(gemma_client.Control, "sleep", lambda self, s: self.check())
    monkeypatch.setattr(config, "LOG_DIR", tmp_path)
    return replies


def read(updates, control=None):
    return gemma_client.extract(b"img", use_cache=False, control=control,
                                on_update=lambda step, text: updates.append((step, text)))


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


def test_reading_stops_when_gemma_takes_too_long(gemma):
    gemma.append([chunk('{"summary": '), 5, chunk('"late"}')])
    began = time.perf_counter()
    with pytest.raises(gemma_client.TookTooLong):
        read([], gemma_client.Control(limit_s=0.1))
    assert time.perf_counter() - began < 2


def test_time_before_gemma_accepts_does_not_count(gemma):
    gemma.append([0.3, chunk('{"summary": "ok"}')])
    assert read([], gemma_client.Control(limit_s=0.1)).summary == "ok"


def test_time_is_added_up_over_several_tries(gemma):
    busy = errors.ServerError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
    gemma += [[chunk("{"), 0.2, busy], [chunk("{"), 0.2, chunk("}")]]
    with pytest.raises(gemma_client.TookTooLong):
        read([], gemma_client.Control(limit_s=0.3))


def test_silent_server_is_asked_again(gemma, monkeypatch):
    monkeypatch.setattr(gemma_client, "NO_ANSWER_S", 0.1)
    gemma += [[5, chunk("{}")], [chunk('{"summary": "ok"}')]]
    assert read([]).summary == "ok"


def test_remove_ends_the_request_at_once(gemma):
    gemma.append([chunk("{"), 5, chunk("}")])
    control = gemma_client.Control()
    threading.Timer(0.2, control.remove).start()
    began = time.perf_counter()
    with pytest.raises(gemma_client.Removed):
        read([], control)
    assert time.perf_counter() - began < 2


def test_what_is_worth_another_try():
    assert gemma_client.worth_retrying(errors.ServerError(503, {"error": {}}))
    assert gemma_client.worth_retrying(limit("RequestsPerMinute", "20s"))
    assert not gemma_client.worth_retrying(limit("GenerateRequestsPerDay", "20s"))
    assert not gemma_client.worth_retrying(errors.ClientError(403, {"error": {}}))
    assert not gemma_client.worth_retrying(gemma_client.TookTooLong())


def test_second_look_has_a_shorter_limit(gemma, monkeypatch):
    monkeypatch.setattr(config, "RELOOK_LIMIT_S", 0.2)
    agent._cache.clear()
    gemma += [[chunk('{"sheet_kind": "floor_plan"}')], [chunk("{"), 5, chunk("}")]]  # no walls: a problem
    control = gemma_client.Control(limit_s=60)
    began = time.perf_counter()
    reading, steps = agent.read_sheet(b"img", True, gemma_client.no_update, control)
    assert time.perf_counter() - began < 2
    assert steps[-1] == "Re-look: stopped, because Gemma took too long; the first reading is used."
    assert any("no walls were read" in w for w in reading.warnings)
