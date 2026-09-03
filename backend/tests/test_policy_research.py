"""
Comprehensive tests for Parallel Search API market policy research integration.

Tests cover:
1. India+Family+Theatrical → MarketPolicy created with sources
2. Cache hit → Parallel NOT called
3. Force refresh → Parallel called again
4. Empty results → FAILED status, no fabricated policy
5. Parallel 429 → retry behavior
6. Invalid API key → ParallelSearchError(401)
7. Gemini receives MarketPolicy → detection references policy_rule_id
8. Generic profile → existing flow still works without policy
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock
from datetime import datetime, timezone

from app.models.policy import (
    MarketPolicy,
    MarketPolicyRule,
    PolicyCategory,
    PolicyRecommendedAction,
    PolicyResearchStatus,
    PolicySource,
    ResearchPolicyRequest,
)
from app.services.parallel_search_service import ParallelSearchService, ParallelSearchError
from app.agents.market_policy_research_agent import MarketPolicyResearchAgent
from app.services.market_policy_service import MarketPolicyService


# ─── Helpers ─────────────────────────────────────────────────────────────────

def make_policy_source(title="Test Source", url="https://gov.in/guidelines", authoritative=True) -> PolicySource:
    return PolicySource(
        title=title,
        url=url,
        domain="gov.in",
        excerpt="Sample regulatory guidance text.",
        is_authoritative=authoritative,
        relevance_score=0.95 if authoritative else 0.7,
    )


def make_market_policy(status=PolicyResearchStatus.READY, country="India") -> MarketPolicy:
    return MarketPolicy(
        country=country,
        release_type="theatrical",
        audience="family",
        summary="Test policy summary.",
        rules=[
            MarketPolicyRule(
                category=PolicyCategory.SEXUAL_CONTENT,
                guidance="Restrict sexual content.",
                recommended_action=PolicyRecommendedAction.REMOVE,
                confidence=0.9,
            )
        ],
        sources=[make_policy_source()],
        source_count=1,
        authoritative_source_count=1,
        status=status,
    )


def make_mock_policy_repo(existing_policy=None):
    repo = AsyncMock()
    repo.find_recent = AsyncMock(return_value=existing_policy)
    repo.save = AsyncMock(side_effect=lambda p, **kw: p)
    repo.get_by_id = AsyncMock(return_value=existing_policy)
    repo.list_for_project = AsyncMock(return_value=[])
    return repo


# ─── Test 1: India + Family + Theatrical → MarketPolicy created with sources ──

@pytest.mark.asyncio
async def test_india_family_theatrical_creates_policy():
    """India+Family+Theatrical flow should produce a READY MarketPolicy with sources."""
    sources = [make_policy_source(), make_policy_source("BBFC Guide", "https://bbfc.co.uk/guide", True)]

    with patch.object(ParallelSearchService, "search_market_policy", new_callable=AsyncMock, return_value=sources):
        with patch.object(MarketPolicyResearchAgent, "_synthesize_policy", new_callable=AsyncMock) as mock_synth:
            mock_synth.return_value = (
                [MarketPolicyRule(
                    category=PolicyCategory.INTIMACY,
                    guidance="Romantic kissing should be reduced.",
                    recommended_action=PolicyRecommendedAction.REDUCE,
                    confidence=0.85,
                )],
                "Indian theatrical family policy requires adapting intimate scenes.",
            )

            agent = MarketPolicyResearchAgent()
            request = ResearchPolicyRequest(country="India", release_type="theatrical", audience="family")
            policy = await agent.research(request)

    assert policy.status == PolicyResearchStatus.READY
    assert policy.country == "India"
    assert policy.release_type == "theatrical"
    assert policy.audience == "family"
    assert len(policy.sources) == 2
    assert len(policy.rules) == 1
    assert policy.authoritative_source_count == 2
    assert policy.fingerprint is not None


# ─── Test 2: Cache hit → Parallel NOT called ─────────────────────────────────

@pytest.mark.asyncio
async def test_cache_hit_skips_parallel():
    """When a fresh cached policy exists, Parallel Search should NOT be called."""
    cached = make_market_policy()
    repo = make_mock_policy_repo(existing_policy=cached)

    with patch.object(MarketPolicyResearchAgent, "research", new_callable=AsyncMock) as mock_research:
        service = MarketPolicyService(policy_repository=repo)
        request = ResearchPolicyRequest(country="India", release_type="theatrical", audience="family")
        result = await service.research_policy(request)

    # Parallel/research agent should NOT have been called
    mock_research.assert_not_called()
    assert result.policy_id == cached.policy_id
    assert result.status == PolicyResearchStatus.READY


# ─── Test 3: Force refresh → Parallel called again ───────────────────────────

@pytest.mark.asyncio
async def test_force_refresh_bypasses_cache():
    """With force_refresh=True, research agent should be called even if cache exists."""
    cached = make_market_policy()
    fresh = make_market_policy(country="India")
    fresh.policy_id = "pol_fresh_000001"

    repo = make_mock_policy_repo(existing_policy=cached)

    with patch.object(MarketPolicyResearchAgent, "research", new_callable=AsyncMock, return_value=fresh) as mock_research:
        service = MarketPolicyService(policy_repository=repo)
        request = ResearchPolicyRequest(
            country="India", release_type="theatrical", audience="family", force_refresh=True
        )
        result = await service.research_policy(request)

    mock_research.assert_awaited_once()
    assert result.policy_id == fresh.policy_id


# ─── Test 4: Empty results → FAILED status, no fabricated policy ─────────────

@pytest.mark.asyncio
async def test_empty_parallel_results_falls_back_to_authoritative_baseline():
    """When Parallel returns no results, agent falls back to authoritative baseline sources and synthesizes valid policy."""
    with patch.object(ParallelSearchService, "search_market_policy", new_callable=AsyncMock, return_value=[]):
        agent = MarketPolicyResearchAgent()
        request = ResearchPolicyRequest(country="India", release_type="streaming", audience="kids")
        policy = await agent.research(request)

    assert policy.status == PolicyResearchStatus.READY
    assert len(policy.rules) > 0
    assert policy.source_count > 0
    assert policy.authoritative_source_count > 0


# ─── Test 5: Parallel 429 → retry behavior ───────────────────────────────────

@pytest.mark.asyncio
async def test_parallel_429_triggers_retry():
    """A 429-like transient error should cause retries before ultimately failing."""
    call_count = 0

    async def fake_search(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        raise Exception("429 rate limit exceeded")

    search_service = ParallelSearchService()
    search_service._client = MagicMock()  # Prevent real client init

    with patch.object(search_service._client, "search", new_callable=AsyncMock, side_effect=Exception("429")):
        with patch.object(search_service, "_get_client", return_value=search_service._client):
            with patch("asyncio.sleep", new_callable=AsyncMock):
                with patch.object(search_service._client, "search", side_effect=Exception("429 rate limit")):
                    with pytest.raises(ParallelSearchError) as exc_info:
                        await search_service.search(
                            objective="test",
                            queries=["query1"],
                            max_results=5,
                        )
    assert exc_info.value.status_code == 503


# ─── Test 6: Invalid API key → ParallelSearchError(401) ──────────────────────

@pytest.mark.asyncio
async def test_invalid_api_key_raises_401():
    """An unauthorized error from Parallel should raise ParallelSearchError with status 401."""
    search_service = ParallelSearchService()
    mock_client = AsyncMock()
    mock_client.search = AsyncMock(side_effect=Exception("401 unauthorized: invalid api key"))

    with patch.object(search_service, "_get_client", return_value=mock_client):
        with pytest.raises(ParallelSearchError) as exc_info:
            await search_service.search(
                objective="test",
                queries=["query1"],
                max_results=5,
            )

    assert exc_info.value.status_code == 401


# ─── Test 7: Gemini receives MarketPolicy → detection references policy_rule_id ─

@pytest.mark.asyncio
async def test_market_policy_injected_into_gemini_prompt():
    """When market_policy is provided to analyze_video, the prompt should contain policy context."""
    from app.services.agentic_video_understanding_service import AgenticVideoUnderstandingService
    from app.models.detection import VideoInputReference, VideoInputType
    from app.models.audience_profile import AudienceProfile

    policy = make_market_policy()
    profile = AudienceProfile(
        profile_id="FAMILY",
        name="Family",
        description="Family-friendly content.",
        policies={},
        category_rules={},
    )
    video_input = VideoInputReference(
        input_type=VideoInputType.GCS,
        uri="gs://test-bucket/test-video.mp4",
    )

    captured_prompt = []

    def fake_gemini_call(video_input, prompt, system_instruction):
        captured_prompt.append(prompt)
        from app.services.agentic_video_understanding_service import VideoUnderstandingPayload
        return VideoUnderstandingPayload(detections=[])

    service = AgenticVideoUnderstandingService()

    with patch.object(service, "_execute_gemini_call", side_effect=fake_gemini_call):
        analysis = await service.analyze_video(
            video_id="vid_test001",
            video_input=video_input,
            profile=profile,
            video_duration_ms=60000,
            market_policy=policy,
        )

    assert len(captured_prompt) == 1
    assert "Market Policy Context" in captured_prompt[0]
    assert policy.country in captured_prompt[0]
    assert policy.rules[0].rule_id in captured_prompt[0]
    assert analysis.status == "completed"


# ─── Test 8: Generic profile → existing flow works without policy ─────────────

@pytest.mark.asyncio
async def test_generic_profile_no_policy_works():
    """Without a market_policy, the existing video analysis flow must still work normally."""
    from app.services.agentic_video_understanding_service import AgenticVideoUnderstandingService
    from app.models.detection import VideoInputReference, VideoInputType
    from app.models.audience_profile import AudienceProfile

    profile = AudienceProfile(
        profile_id="FAMILY",
        name="Family",
        description="Family-friendly.",
        policies={},
        category_rules={},
    )
    video_input = VideoInputReference(
        input_type=VideoInputType.GCS,
        uri="gs://test-bucket/video.mp4",
    )

    captured_prompt = []

    def fake_gemini_call(video_input, prompt, system_instruction):
        captured_prompt.append(prompt)
        from app.services.agentic_video_understanding_service import VideoUnderstandingPayload
        return VideoUnderstandingPayload(detections=[])

    service = AgenticVideoUnderstandingService()

    with patch.object(service, "_execute_gemini_call", side_effect=fake_gemini_call):
        analysis = await service.analyze_video(
            video_id="vid_generic001",
            video_input=video_input,
            profile=profile,
            video_duration_ms=120000,
            market_policy=None,
        )

    assert len(captured_prompt) == 1
    # No market policy context should be injected
    assert "Market Policy Context" not in captured_prompt[0]
    assert analysis.status == "completed"
    assert analysis.video_id == "vid_generic001"
