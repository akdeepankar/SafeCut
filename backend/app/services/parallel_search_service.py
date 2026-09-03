"""Parallel Search API integration service for SafeCut market policy research."""
import asyncio
import hashlib
import time
from typing import List, Optional
from app.config.settings import settings
from app.config.logging import get_logger
from app.models.policy import PolicySource
from app.core.exceptions import SafeCutException

logger = get_logger(__name__)

# Authoritative domain patterns for source ranking
AUTHORITATIVE_DOMAINS = [
    "cbfcindia.gov.in",
    "mib.gov.in",
    "fcc.gov",
    "ofcom.org.uk",
    "bbfc.co.uk",
    "mpaa.org",
    "eirin.jp",
    "cnc.fr",
    "gov.au",
    "gov.in",
    "gov.uk",
    "gov.sg",
    "gov.ca",
    "gov.nz",
    "censor.ie",
    "medienboard.de",
    "fsk.de",
    "catalonya.gov",
    "acma.gov.au",
    "classificationoffice.govt.nz",
]


class ParallelSearchError(SafeCutException):
    """Raised when Parallel Search API call fails."""
    def __init__(self, message: str, status_code: int = 503, details: dict = None):
        super().__init__(status_code=status_code, message=message, details=details or {})


class ParallelSearchService:
    """
    Service for executing web research queries via the Parallel Search API.
    Returns structured PolicySource objects for policy synthesis.
    """

    MAX_RETRIES = 3
    RETRY_DELAYS = [0, 2, 4]  # seconds between attempts

    def __init__(self) -> None:
        self._client = None

    def _get_client(self):
        """Lazily initializes the AsyncParallel client."""
        if self._client is None:
            api_key = settings.PARALLEL_API_KEY
            if not api_key:
                raise ParallelSearchError(
                    message="PARALLEL_API_KEY is not configured. Cannot perform market policy research.",
                    status_code=503,
                )
            try:
                from parallel import AsyncParallel
                import os
                os.environ["PARALLEL_API_KEY"] = api_key
                self._client = AsyncParallel()
                logger.info("[ParallelSearchService] AsyncParallel client initialized")
            except ImportError:
                raise ParallelSearchError(
                    message="parallel-web package is not installed. Run: pip install 'parallel-web>=1.0.1'",
                    status_code=503,
                )
        return self._client

    def _is_authoritative_domain(self, url: str) -> bool:
        """Checks if a URL belongs to a known authoritative/government source."""
        url_lower = url.lower()
        return any(domain in url_lower for domain in AUTHORITATIVE_DOMAINS)

    def _extract_domain(self, url: str) -> Optional[str]:
        """Extracts domain from a URL."""
        try:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            return parsed.netloc or None
        except Exception:
            return None

    def _parse_results(self, raw_results: any) -> List[PolicySource]:
        """Parses Parallel Search API results into PolicySource objects."""
        sources = []
        try:
            # Parallel returns a SearchResult object with .results (list of WebSearchResult)
            items = []
            if hasattr(raw_results, "results") and raw_results.results is not None:
                items = raw_results.results
            elif isinstance(raw_results, dict) and "results" in raw_results:
                items = raw_results["results"]
            elif isinstance(raw_results, (list, tuple)):
                items = list(raw_results)
            elif hasattr(raw_results, "__iter__"):
                items = list(raw_results)

            seen_urls = set()
            for item in items:
                # Handle both object-style (WebSearchResult) and dict-style results
                if hasattr(item, "url"):
                    url = getattr(item, "url", "") or ""
                    title = getattr(item, "title", "") or ""
                    raw_excerpts = getattr(item, "excerpts", None) or getattr(item, "content", None) or getattr(item, "snippet", None) or getattr(item, "excerpt", None) or ""
                    published_at = str(getattr(item, "publish_date", "") or getattr(item, "published_at", "") or "")
                elif isinstance(item, dict):
                    url = item.get("url", "") or ""
                    title = item.get("title", "") or ""
                    raw_excerpts = item.get("excerpts") or item.get("content") or item.get("snippet") or item.get("excerpt") or ""
                    published_at = str(item.get("publish_date", "") or item.get("published_at", "") or "")
                else:
                    continue

                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                if isinstance(raw_excerpts, (list, tuple)):
                    excerpt = "\n".join(str(e) for e in raw_excerpts if e)
                else:
                    excerpt = str(raw_excerpts or "")

                domain = self._extract_domain(url)
                is_auth = self._is_authoritative_domain(url)

                sources.append(PolicySource(
                    title=str(title)[:200],
                    url=str(url)[:500],
                    domain=domain,
                    excerpt=str(excerpt)[:1000],
                    published_at=published_at or None,
                    is_authoritative=is_auth,
                    relevance_score=0.95 if is_auth else 0.7,
                ))
        except Exception as e:
            logger.warning(f"[ParallelSearchService] Error parsing results: {e}")

        # Sort: authoritative first, then by relevance
        sources.sort(key=lambda s: (not s.is_authoritative, -s.relevance_score))
        return sources

    async def search(
        self,
        objective: str,
        queries: List[str],
        max_results: int = 10,
    ) -> List[PolicySource]:
        """
        Executes a Parallel Search with retries.
        Returns deduplicated, ranked PolicySource objects.
        """
        client = self._get_client()
        last_error = None

        for attempt, delay in enumerate(self.RETRY_DELAYS):
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                start = time.perf_counter()
                raw = await client.search(
                    objective=objective,
                    search_queries=queries,
                )
                elapsed = (time.perf_counter() - start) * 1000
                sources = self._parse_results(raw)
                if max_results and len(sources) > max_results:
                    sources = sources[:max_results]
                logger.info(
                    f"[Parallel] Search completed results={len(sources)} duration={elapsed:.0f}ms attempt={attempt + 1}"
                )
                return sources
            except Exception as e:
                err_str = str(e)
                # Do not retry auth errors
                if '401' in err_str or '403' in err_str or 'unauthorized' in err_str.lower() or 'invalid api key' in err_str.lower():
                    logger.error(f"[ParallelSearchService] Auth error — will not retry: {e}")
                    raise ParallelSearchError(
                        message="Invalid or unauthorized PARALLEL_API_KEY. Check your configuration.",
                        status_code=401,
                        details={"error": err_str},
                    )
                logger.warning(f"[ParallelSearchService] Search attempt {attempt + 1} failed: {e}")
                last_error = e

        raise ParallelSearchError(
            message="Parallel Search API is temporarily unavailable. Market research could not be completed.",
            status_code=503,
            details={"error": str(last_error)},
        )

    async def search_market_policy(
        self,
        country: str,
        release_type: str,
        audience: str,
    ) -> List[PolicySource]:
        """
        Executes multiple targeted searches for a specific market+release+audience combination.
        Returns merged, ranked, deduplicated sources.
        """
        logger.info(
            f"[PolicyResearch] Starting market research country={country} release={release_type} audience={audience}"
        )

        queries = self._build_queries(country, release_type, audience)
        objective = (
            f"Find current, authoritative content classification and certification guidelines for "
            f"{country} {release_type} releases targeting {audience} audiences. "
            f"Include official regulatory body guidance, rating system requirements, and content restrictions."
        )

        sources = await self.search(
            objective=objective,
            queries=queries,
            max_results=15,
        )

        authoritative = [s for s in sources if s.is_authoritative]
        logger.info(
            f"[PolicyResearch] Selected authoritative_sources={len(authoritative)} total_sources={len(sources)}"
        )
        return sources

    def _build_queries(self, country: str, release_type: str, audience: str) -> List[str]:
        """Generates targeted search queries for a given market profile."""
        c = country
        r = release_type
        a = audience

        # Regulatory body lookup
        REGULATOR_MAP = {
            "india": "CBFC",
            "united states": "MPAA",
            "usa": "MPAA",
            "us": "MPAA",
            "uk": "BBFC",
            "united kingdom": "BBFC",
            "australia": "Australian Classification Board",
            "canada": "TIFF film classification",
            "germany": "FSK",
            "france": "CNC",
            "japan": "Eirin",
            "singapore": "IMDA Singapore",
            "new zealand": "NZ Classification Office",
        }
        regulator = REGULATOR_MAP.get(c.lower(), f"{c} film classification board")

        queries = [
            f"{c} {r} film certification guidelines {a} audience content restrictions current",
            f"{regulator} current {r} classification rules sexual content violence profanity",
            f"{c} {a} audience content guidelines intimacy language drugs alcohol",
            f"{c} film classification {a} rating requirements {r} current regulations",
            f"{regulator} {a} certification guidance content rules current",
            f"{c} cultural sensitivity content rules {r} {a}",
        ]
        return queries
