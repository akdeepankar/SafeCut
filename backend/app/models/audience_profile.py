from datetime import datetime, timezone
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field, ConfigDict
from app.models.enums import (
    ContentCategory,
    LanguageSubtype,
    ContentSeverity,
    PolicyAction,
    AudienceProfileType,
)


class SubtypePolicyRule(BaseModel):
    """Rule overriding policy actions for specific subtypes and severities."""
    low: Optional[PolicyAction] = None
    medium: Optional[PolicyAction] = None
    high: Optional[PolicyAction] = None


class CategoryPolicyRule(BaseModel):
    """Extensible rule configuration for a content category."""
    default: Optional[PolicyAction] = None
    by_severity: Optional[Dict[ContentSeverity, PolicyAction]] = Field(default_factory=dict)
    by_subtype: Optional[Dict[str, SubtypePolicyRule]] = Field(default_factory=dict)


class AudienceProfile(BaseModel):
    """Audience Profile model defining policy actions across content sensitivity categories."""
    profile_id: str = Field(..., description="Unique profile identifier (e.g., 'FAMILY', 'prof_custom123').")
    name: str = Field(..., description="Display name of the audience profile.")
    description: Optional[str] = Field(None, description="Human-readable description of target audience.")
    is_builtin: bool = Field(default=False, description="Whether this is a standard SafeCut built-in profile.")
    policies: Dict[ContentCategory, PolicyAction] = Field(
        ...,
        description="Top-level default policy actions for each content category."
    )
    rules: Optional[Dict[str, CategoryPolicyRule]] = Field(
        default_factory=dict,
        description="Optional granular rules for subtype and severity overrides."
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "profile_id": "FAMILY",
                "name": "Family",
                "is_builtin": True,
                "policies": {
                    "intimacy": "ADAPT",
                    "sexual_content": "ADAPT",
                    "graphic_violence": "ADAPT",
                    "general_violence": "FLAG",
                    "language": "ADAPT",
                    "substance_use": "FLAG",
                    "disturbing_imagery": "FLAG",
                    "cultural_sensitivity": "HUMAN_REVIEW",
                },
            }
        }
    )

    def resolve_action(
        self,
        category: ContentCategory,
        subtype: Optional[str] = None,
        severity: Optional[ContentSeverity] = None,
    ) -> PolicyAction:
        """
        Resolves the mandated policy action for a detected event.
        Guarantees that CULTURAL_SENSITIVITY always resolves to HUMAN_REVIEW.
        """
        if category == ContentCategory.CULTURAL_SENSITIVITY:
            return PolicyAction.HUMAN_REVIEW

        # Check for granular rules
        cat_key = category.value if isinstance(category, ContentCategory) else str(category)
        if self.rules and cat_key in self.rules:
            cat_rule = self.rules[cat_key]
            
            # 1. Check subtype rule
            if subtype and cat_rule.by_subtype and subtype in cat_rule.by_subtype:
                subtype_rule = cat_rule.by_subtype[subtype]
                if severity:
                    sev_val = severity.value if isinstance(severity, ContentSeverity) else str(severity)
                    action = getattr(subtype_rule, sev_val.lower(), None)
                    if action:
                        return action
            
            # 2. Check general category severity rule
            if severity and cat_rule.by_severity and severity in cat_rule.by_severity:
                return cat_rule.by_severity[severity]

            # 3. Check category rule default
            if cat_rule.default:
                return cat_rule.default

        # Fallback to top-level category default policy
        return self.policies.get(category, PolicyAction.FLAG)


class CreateCustomProfileRequest(BaseModel):
    """Request payload for creating a custom audience profile."""
    name: str = Field(..., min_length=1, max_length=100, description="Name of the custom profile.")
    description: Optional[str] = Field(None, description="Optional description of the custom profile.")
    policies: Dict[ContentCategory, PolicyAction] = Field(
        ...,
        description="Policy mapping for all content categories."
    )
    rules: Optional[Dict[str, CategoryPolicyRule]] = Field(
        default_factory=dict,
        description="Optional granular rules for subtype and severity overrides."
    )


class AudienceProfileResponse(BaseModel):
    """API response model for audience profiles."""
    profile_id: str
    name: str
    description: Optional[str] = None
    is_builtin: bool
    policies: Dict[str, str]
    rules: Optional[Dict[str, Any]] = None
    created_at: datetime
