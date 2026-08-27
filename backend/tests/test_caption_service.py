import json
import pytest
import httpx
from unittest.mock import MagicMock, patch, AsyncMock

from app.services.caption_service import (
    CaptionService,
    CaptionResult,
    CaptionUnavailableError,
    CaptionTransientNetworkError,
)

SAMPLE_JSON3 = {
    "events": [
        {
            "tStartMs": 1000,
            "dDurationMs": 2500,
            "segs": [
                {"utf8": "Hello", "tOffsetMs": 0},
                {"utf8": " world", "tOffsetMs": 500},
            ],
        }
    ]
}


@pytest.mark.asyncio
async def test_caption_fetch_success_first_attempt():
    """Verifies that a 200 OK response on the first attempt parses JSON3 captions properly."""
    mock_transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=SAMPLE_JSON3)
    )
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=3, base_backoff_sec=0.01)

    segments = await service._parse_json3_captions("https://example.com/caption.json3")
    assert len(segments) == 1
    assert segments[0]["start_ms"] == 1000
    assert segments[0]["end_ms"] == 3500
    assert segments[0]["text"] == "Hello world"
    assert len(segments[0]["words"]) == 2


@pytest.mark.asyncio
async def test_caption_fetch_transient_remote_protocol_error_retry_success():
    """Simulates httpx.RemoteProtocolError on attempt 1, succeeding on attempt 2."""
    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json=SAMPLE_JSON3)

    mock_transport = httpx.MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=3, base_backoff_sec=0.01)

    retries = []

    def on_retry(attempt, exc, delay):
        retries.append((attempt, exc))

    segments = await service._parse_json3_captions(
        "https://example.com/caption.json3",
        on_retry=on_retry,
    )
    assert len(segments) == 1
    assert call_count == 2
    assert len(retries) == 1
    assert retries[0][0] == 1
    assert isinstance(retries[0][1], httpx.RemoteProtocolError)


@pytest.mark.asyncio
async def test_caption_fetch_503_retry_success():
    """Simulates HTTP 503 Service Unavailable on attempt 1, succeeding on attempt 2."""
    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, json=SAMPLE_JSON3)

    mock_transport = httpx.MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=3, base_backoff_sec=0.01)

    segments = await service._parse_json3_captions("https://example.com/caption.json3")
    assert len(segments) == 1
    assert call_count == 2


@pytest.mark.asyncio
async def test_caption_fetch_429_rate_limit_retry():
    """Simulates HTTP 429 Rate Limit on attempt 1, succeeding on attempt 2."""
    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(429, text="Too Many Requests")
        return httpx.Response(200, json=SAMPLE_JSON3)

    mock_transport = httpx.MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=3, base_backoff_sec=0.01)

    segments = await service._parse_json3_captions("https://example.com/caption.json3")
    assert len(segments) == 1
    assert call_count == 2


@pytest.mark.asyncio
async def test_caption_fetch_permanent_404_no_excessive_retries():
    """Verifies that permanent 404 raises CaptionUnavailableError immediately without retry exhaustion."""
    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        return httpx.Response(404, text="Not Found")

    mock_transport = httpx.MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=4, base_backoff_sec=0.01)

    with pytest.raises(CaptionUnavailableError):
        await service._parse_json3_captions("https://example.com/caption.json3")

    # Should only be called once, no wasteful retries on 404
    assert call_count == 1


@pytest.mark.asyncio
async def test_caption_fetch_exhaustion_raises_transient_network_error():
    """Verifies that persistent network disconnect raises CaptionTransientNetworkError after max retries."""
    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        raise httpx.ConnectError("Connection refused")

    mock_transport = httpx.MockTransport(mock_handler)
    client = httpx.AsyncClient(transport=mock_transport)
    service = CaptionService(http_client=client, max_retries=3, base_backoff_sec=0.01)

    with pytest.raises(CaptionTransientNetworkError):
        await service._parse_json3_captions("https://example.com/caption.json3")

    assert call_count == 3


@pytest.mark.asyncio
async def test_get_captions_end_to_end_with_retry_and_parsing():
    """Tests end-to-end get_captions with info extraction and resilient fetching."""
    service = CaptionService(max_retries=2, base_backoff_sec=0.01)

    mock_info = {
        "subtitles": {},
        "automatic_captions": {
            "en": [{"ext": "json3", "url": "https://example.com/auto_en.json3"}]
        },
    }

    call_count = 0

    def mock_handler(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json=SAMPLE_JSON3)

    mock_transport = httpx.MockTransport(mock_handler)
    service._client = httpx.AsyncClient(transport=mock_transport)

    with patch.object(service, "_extract_subtitle_info", return_value=mock_info):
        result = await service.get_captions("https://www.youtube.com/watch?v=mock_video")

    assert result.available is True
    assert result.is_manual is False
    assert result.language == "en"
    assert len(result.raw_segments) == 1
    assert result.raw_segments[0]["text"] == "Hello world"
    assert call_count == 2
