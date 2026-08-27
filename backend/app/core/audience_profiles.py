from typing import Dict, List
from app.models.enums import (
    ContentCategory,
    LanguageSubtype,
    ContentSeverity,
    PolicyAction,
    AudienceProfileType,
)
from app.models.audience_profile import AudienceProfile, CategoryPolicyRule, SubtypePolicyRule

BUILTIN_PROFILES: Dict[str, AudienceProfile] = {
    AudienceProfileType.FAMILY.value: AudienceProfile(
        profile_id=AudienceProfileType.FAMILY.value,
        name="Family",
        description="Appropriate for co-viewing across age groups; adapts strong language, intimacy, and graphic violence.",
        is_builtin=True,
        policies={
            ContentCategory.INTIMACY: PolicyAction.ADAPT,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GRAPHIC_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.FLAG,
            ContentCategory.LANGUAGE: PolicyAction.ADAPT,
            ContentCategory.SUBSTANCE_USE: PolicyAction.FLAG,
            ContentCategory.DISTURBING_IMAGERY: PolicyAction.FLAG,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.HUMAN_REVIEW,
        },
        rules={},
    ),
    AudienceProfileType.KIDS.value: AudienceProfile(
        profile_id=AudienceProfileType.KIDS.value,
        name="Kids",
        description="Strict protection for young children; adapts all violence, language, substance use, and mature themes.",
        is_builtin=True,
        policies={
            ContentCategory.INTIMACY: PolicyAction.ADAPT,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GRAPHIC_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.LANGUAGE: PolicyAction.ADAPT,
            ContentCategory.SUBSTANCE_USE: PolicyAction.ADAPT,
            ContentCategory.DISTURBING_IMAGERY: PolicyAction.ADAPT,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.HUMAN_REVIEW,
        },
        rules={},
    ),
    AudienceProfileType.TEEN.value: AudienceProfile(
        profile_id=AudienceProfileType.TEEN.value,
        name="Teen",
        description="Allows mild language and standard action violence; flags or adapts explicit content.",
        is_builtin=True,
        policies={
            ContentCategory.INTIMACY: PolicyAction.FLAG,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GRAPHIC_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.ALLOW,
            ContentCategory.LANGUAGE: PolicyAction.FLAG,
            ContentCategory.SUBSTANCE_USE: PolicyAction.FLAG,
            ContentCategory.DISTURBING_IMAGERY: PolicyAction.FLAG,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.HUMAN_REVIEW,
        },
        rules={
            ContentCategory.LANGUAGE.value: CategoryPolicyRule(
                default=PolicyAction.FLAG,
                by_subtype={
                    LanguageSubtype.PROFANITY.value: SubtypePolicyRule(
                        low=PolicyAction.ALLOW,
                        medium=PolicyAction.FLAG,
                        high=PolicyAction.ADAPT,
                    ),
                    LanguageSubtype.EXPLICIT_DIALOGUE.value: SubtypePolicyRule(
                        low=PolicyAction.ALLOW,
                        medium=PolicyAction.FLAG,
                        high=PolicyAction.ADAPT,
                    ),
                },
            ),
        },
    ),
    AudienceProfileType.AIRLINE.value: AudienceProfile(
        profile_id=AudienceProfileType.AIRLINE.value,
        name="Airline In-Flight",
        description="Compliant with commercial in-flight entertainment standards; adapts sexual content, severe profanity, and disturbing imagery.",
        is_builtin=True,
        policies={
            ContentCategory.INTIMACY: PolicyAction.ADAPT,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GRAPHIC_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.FLAG,
            ContentCategory.LANGUAGE: PolicyAction.ADAPT,
            ContentCategory.SUBSTANCE_USE: PolicyAction.FLAG,
            ContentCategory.DISTURBING_IMAGERY: PolicyAction.ADAPT,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.HUMAN_REVIEW,
        },
        rules={},
    ),
    AudienceProfileType.SCHOOL.value: AudienceProfile(
        profile_id=AudienceProfileType.SCHOOL.value,
        name="Educational / Classroom",
        description="Appropriate for classroom and educational environments; eliminates substance use, graphic violence, and bad language.",
        is_builtin=True,
        policies={
            ContentCategory.INTIMACY: PolicyAction.ADAPT,
            ContentCategory.SEXUAL_CONTENT: PolicyAction.ADAPT,
            ContentCategory.GRAPHIC_VIOLENCE: PolicyAction.ADAPT,
            ContentCategory.GENERAL_VIOLENCE: PolicyAction.FLAG,
            ContentCategory.LANGUAGE: PolicyAction.ADAPT,
            ContentCategory.SUBSTANCE_USE: PolicyAction.ADAPT,
            ContentCategory.DISTURBING_IMAGERY: PolicyAction.ADAPT,
            ContentCategory.CULTURAL_SENSITIVITY: PolicyAction.HUMAN_REVIEW,
        },
        rules={},
    ),
}


def get_builtin_profile(profile_id: str) -> AudienceProfile:
    """Returns a copy of a built-in audience profile if found."""
    key = profile_id.upper()
    if key in BUILTIN_PROFILES:
        return BUILTIN_PROFILES[key].model_copy(deep=True)
    raise KeyError(f"Builtin profile '{profile_id}' not found.")


def get_all_builtin_profiles() -> List[AudienceProfile]:
    """Returns all built-in audience profiles."""
    return [p.model_copy(deep=True) for p in BUILTIN_PROFILES.values()]
