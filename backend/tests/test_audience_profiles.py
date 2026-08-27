import pytest
from app.models.enums import (
    ContentCategory,
    LanguageSubtype,
    ContentSeverity,
    PolicyAction,
    AudienceProfileType,
)
from app.models.audience_profile import (
    AudienceProfile,
    CategoryPolicyRule,
    SubtypePolicyRule,
    CreateCustomProfileRequest,
)
from app.core.audience_profiles import get_all_builtin_profiles, get_builtin_profile
from app.services.audience_profile_service import AudienceProfileService
from app.repositories.memory.audience_profile_repository import InMemoryAudienceProfileRepository


def test_builtin_profiles_exist():
    profiles = get_all_builtin_profiles()
    assert len(profiles) >= 5
    ids = {p.profile_id for p in profiles}
    assert {"FAMILY", "KIDS", "TEEN", "AIRLINE", "SCHOOL"}.issubset(ids)


def test_cultural_sensitivity_always_resolves_human_review():
    for profile_id in ["FAMILY", "KIDS", "TEEN", "AIRLINE", "SCHOOL"]:
        profile = get_builtin_profile(profile_id)
        for sev in [ContentSeverity.LOW, ContentSeverity.MEDIUM, ContentSeverity.HIGH]:
            action = profile.resolve_action(
                category=ContentCategory.CULTURAL_SENSITIVITY,
                severity=sev,
            )
            assert action == PolicyAction.HUMAN_REVIEW


def test_teen_profile_subtype_rules():
    teen = get_builtin_profile("TEEN")
    # Teen allows low profanity
    act_low = teen.resolve_action(
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        severity=ContentSeverity.LOW,
    )
    assert act_low == PolicyAction.ALLOW

    # Teen flags medium profanity
    act_med = teen.resolve_action(
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        severity=ContentSeverity.MEDIUM,
    )
    assert act_med == PolicyAction.FLAG

    # Teen adapts high profanity
    act_high = teen.resolve_action(
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        severity=ContentSeverity.HIGH,
    )
    assert act_high == PolicyAction.ADAPT


def test_kids_profile_strict_rules():
    kids = get_builtin_profile("KIDS")
    for cat in [
        ContentCategory.INTIMACY,
        ContentCategory.SEXUAL_CONTENT,
        ContentCategory.GRAPHIC_VIOLENCE,
        ContentCategory.GENERAL_VIOLENCE,
        ContentCategory.LANGUAGE,
        ContentCategory.SUBSTANCE_USE,
        ContentCategory.DISTURBING_IMAGERY,
    ]:
        action = kids.resolve_action(category=cat, severity=ContentSeverity.LOW)
        assert action == PolicyAction.ADAPT


@pytest.mark.asyncio
async def test_audience_profile_service_custom_creation():
    repo = InMemoryAudienceProfileRepository()
    service = AudienceProfileService(profile_repository=repo)

    req = CreateCustomProfileRequest(
        name="Custom Workplace",
        description="Strict on profanity and sexual content; allows mild violence.",
        policies={
            ContentCategory.LANGUAGE: PolicyAction.ADAPT,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.ALLOW,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.ALLOW,  # Should be overridden to HUMAN_REVIEW
        },
    )

    created = await service.create_custom_profile(req)
    assert created.name == "Custom Workplace"
    assert created.is_builtin is False
    assert created.policies[ContentCategory.CULTURAL_SENSITIVITY.value] == PolicyAction.HUMAN_REVIEW.value

    # Fetch it back
    fetched = await service.get_profile(created.profile_id)
    assert fetched.profile_id == created.profile_id
    assert fetched.name == "Custom Workplace"
