"""Market policy models for Parallel-researched content adaptation policies."""
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
import uuid


class PolicyCategory(str, Enum):
    SEXUAL_CONTENT = "SEXUAL_CONTENT"
    INTIMACY = "INTIMACY"
    VIOLENCE = "VIOLENCE"
    GORE = "GORE"
    PROFANITY = "PROFANITY"
    DRUGS = "DRUGS"
    ALCOHOL = "ALCOHOL"
    RELIGIOUS_SENSITIVITY = "RELIGIOUS_SENSITIVITY"
    CULTURAL_SENSITIVITY = "CULTURAL_SENSITIVITY"
    POLITICAL_SENSITIVITY = "POLITICAL_SENSITIVITY"
    OTHER = "OTHER"


class PolicyRecommendedAction(str, Enum):
    ALLOW = "ALLOW"
    REVIEW = "REVIEW"
    ADAPT = "ADAPT"
    REDUCE = "REDUCE"
    REMOVE = "REMOVE"


class PolicyResearchStatus(str, Enum):
    PENDING = "pending"
    SEARCHING = "searching"
    SYNTHESIZING = "synthesizing"
    READY = "ready"
    FAILED = "failed"
    STALE = "stale"


class PolicySource(BaseModel):
    """A web source found by Parallel Search that informs the policy."""
    source_id: str = Field(default_factory=lambda: f"src_{uuid.uuid4().hex[:8]}")
    title: str
    url: str
    domain: Optional[str] = None
    excerpt: str = ""
    published_at: Optional[str] = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    relevance_score: float = Field(default=1.0, ge=0.0, le=1.0)
    is_authoritative: bool = False


class MarketPolicyRule(BaseModel):
    """A single content guidance rule derived from research."""
    rule_id: str = Field(default_factory=lambda: f"rule_{uuid.uuid4().hex[:8]}")
    category: PolicyCategory
    guidance: str
    severity: str = "medium"  # low, medium, high
    recommended_action: PolicyRecommendedAction
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source_ids: List[str] = Field(default_factory=list)
    notes: Optional[str] = None


class MarketPolicy(BaseModel):
    """A Parallel-researched, structured content adaptation policy for a specific market."""
    policy_id: str = Field(default_factory=lambda: f"pol_{uuid.uuid4().hex[:12]}")
    country: str
    release_type: str  # theatrical, streaming, broadcast, educational, airline
    audience: str  # family, kids, teen, adult
    summary: str = ""
    rules: List[MarketPolicyRule] = Field(default_factory=list)
    sources: List[PolicySource] = Field(default_factory=list)
    search_queries_used: List[str] = Field(default_factory=list)
    source_count: int = 0
    authoritative_source_count: int = 0
    status: PolicyResearchStatus = PolicyResearchStatus.READY
    version: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    fingerprint: Optional[str] = None
    error: Optional[str] = None


class ResearchPolicyRequest(BaseModel):
    """Request to research a market-specific content policy."""
    country: str = Field(..., description="Target country/market (e.g. 'India', 'United States', 'UK')")
    release_type: str = Field(..., description="Release type: theatrical, streaming, broadcast, educational, airline")
    audience: str = Field(..., description="Target audience: family, kids, teen, adult")
    force_refresh: bool = Field(default=False, description="Force new research even if recent policy exists")
    project_id: Optional[str] = Field(default=None, description="Associate policy with a project")


class PolicyResearchProgress(BaseModel):
    """SSE-compatible progress payload for policy research."""
    status: PolicyResearchStatus
    message: str
    country: Optional[str] = None
    release_type: Optional[str] = None
    audience: Optional[str] = None
    source_count: int = 0
    policy_id: Optional[str] = None
