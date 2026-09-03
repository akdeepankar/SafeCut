export type PolicyCategory =
  | 'SEXUAL_CONTENT'
  | 'INTIMACY'
  | 'VIOLENCE'
  | 'GORE'
  | 'PROFANITY'
  | 'DRUGS'
  | 'ALCOHOL'
  | 'RELIGIOUS_SENSITIVITY'
  | 'CULTURAL_SENSITIVITY'
  | 'POLITICAL_SENSITIVITY'
  | 'OTHER';

export type PolicyRecommendedAction = 'ALLOW' | 'REVIEW' | 'ADAPT' | 'REDUCE' | 'REMOVE';

export type PolicyResearchStatus = 'pending' | 'searching' | 'synthesizing' | 'ready' | 'failed' | 'stale';

export interface PolicySource {
  source_id: string;
  title: string;
  url: string;
  domain?: string;
  excerpt: string;
  published_at?: string;
  retrieved_at: string;
  relevance_score: number;
  is_authoritative: boolean;
}

export interface MarketPolicyRule {
  rule_id: string;
  category: PolicyCategory;
  guidance: string;
  severity: string;
  recommended_action: PolicyRecommendedAction;
  confidence: number;
  source_ids: string[];
  notes?: string;
}

export interface MarketPolicy {
  policy_id: string;
  country: string;
  release_type: string;
  audience: string;
  summary: string;
  rules: MarketPolicyRule[];
  sources: PolicySource[];
  search_queries_used: string[];
  source_count: number;
  authoritative_source_count: number;
  status: PolicyResearchStatus;
  version: number;
  created_at: string;
  retrieved_at: string;
  fingerprint?: string;
  error?: string;
}

export interface ResearchPolicyRequest {
  country: string;
  release_type: string;
  audience: string;
  force_refresh?: boolean;
  project_id?: string;
}
