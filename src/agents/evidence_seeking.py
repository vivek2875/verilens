"""
Evidence Seeking Agent - 3-stage evidence retrieval pipeline
Stage 1: Internet Search
Stage 2: Credibility Check
Stage 3: Content Extraction
"""

from typing import List, Dict, Any
from dataclasses import dataclass
from loguru import logger
from datetime import datetime
import yaml
import os
import sys
import re
import math
import requests
sys.path.append('..')
from src.utils.web_scraper import WebScraper
from src.utils.credibility_checker import CredibilityChecker
from src.utils.events import as_emitter

@dataclass
class Evidence:
    """Single piece of evidence"""
    source_url: str
    source_name: str
    passage: str
    retrieved_at: str
    credibility_score: float = 0.85


@dataclass
class EvidenceResult:
    """Result from Evidence Seeking Agent"""
    subclaim_text: str
    queries: List[str]
    evidence: List[Evidence]
    total_sources: int

class EvidenceSeekingAgent:
    """
    Agent 3: Evidence Seeking

    Three-stage pipeline:
    1. Internet Search (DuckDuckGo/SerperAPI)
    2. Credibility Assessment (Heuristic/MBFC)
    3. Content Extraction (BeautifulSoup)
    """

    def __init__(self, config: Dict[str, Any] = None,llm_interface=None):
        """
        Initialize Evidence Seeking Agent.

        Args:
            config: Configuration dictionary
        """
        self.config = config or {}

        # Initialize components
        scraper_config = self.config.get('scraping', {}).copy()
        # The agent config exposes this setting directly.  Pass it through to
        # WebScraper rather than silently using its 10-second default.
        scraper_config.setdefault('requests', {})['timeout'] = int(self.config.get('extraction_timeout', 8))
        self.scraper = WebScraper(scraper_config)
        self.credibility = CredibilityChecker(self.config.get('credibility', {}))

        # Configuration
        self.max_results = max(1, int(self.config.get('max_search_results', 5)))
        self.max_sources_per_subclaim = max(1, int(self.config.get('max_sources_per_subclaim', 4)))
        self.max_retrieval_attempts = max(self.max_sources_per_subclaim, int(self.config.get('max_retrieval_attempts', 9)))
        self.search_timeout = max(1, int(self.config.get('search_timeout', 8)))
        self.min_relevance_score = float(self.config.get('min_relevance_score', 0.18))
        self.credibility_threshold = self.config.get('credibility_threshold', 'medium')
        self.max_passages = self.config.get('max_passages_per_source', 3)
        # LLM extraction costs one call per web page and rewrites the source text, which
        # would make the debate's quote check verify paraphrases. Off by default.
        self.use_llm_extraction = bool(self.config.get('llm_extraction', False))
        self.passages_per_page = int(self.config.get('passages_per_page', 3))
        self.passage_chars = int(self.config.get('passage_chars', 500))
        self.llm = llm_interface
        logger.info("Evidence Seeking Agent initialized")
        
        # Load prompts
        self.prompt_template = None
        try:
            prompt_path = os.path.join(os.path.dirname(__file__), '../../config/agent_prompt.yaml')
            with open(prompt_path, 'r') as f:
                self.prompt_template = yaml.safe_load(f).get('evidence_seeking', '')
        except Exception as e:
            logger.warning(f"Could not load agent_prompt.yaml: {e}")

    def process(self, query_results: List[Any], on_event=None) -> List[EvidenceResult]:
        """
        Retrieve evidence for all queries.

        Args:
            query_results: List of QueryResult objects

        Returns:
            List of EvidenceResult objects
        """
        logger.info(f"Seeking evidence for {len(query_results)} subclaims")

        emit = as_emitter(on_event)
        results = []
        evidence_id_counter = 0
        for qi, qr in enumerate(query_results):
            evidence_list = []
            accepted_sources = 0
            attempted_urls = 0
            seen_urls, seen_passages = set(), set()
            queries = list(dict.fromkeys(qr.queries or []))
            # A second formulation is only used when the initial queries did not
            # produce useful evidence. It prevents one poor query formulation from
            # turning a well-documented claim into "unverifiable".
            for suffix in (" evidence", " official source"):
                alternate = f"{qr.subclaim_text}{suffix}".strip()
                if alternate and alternate not in queries:
                    queries.append(alternate)
            for query in queries:
                if accepted_sources >= self.max_sources_per_subclaim or attempted_urls >= self.max_retrieval_attempts:
                    break
                # Stage 1: Search
                emit("search", subclaim_index=qi, query=query)
                search_results = self._search_web(query, "HoVER")

                # Stage 2 & 3: Check credibility and extract content
                for url in search_results:
                    if accepted_sources >= self.max_sources_per_subclaim or attempted_urls >= self.max_retrieval_attempts:
                        break
                    normalized_url = url.split('#', 1)[0].rstrip('/')
                    if not normalized_url or normalized_url in seen_urls:
                        continue
                    seen_urls.add(normalized_url)
                    attempted_urls += 1
                    try:

                        # Content extraction
                        content = self.scraper.scrape(url)
                        full_text = getattr(content, 'text', str(content)) or ''
                        content_text = full_text[:5000]
                        passages = []
                        # 1. Optional LLM extraction
                        if self.use_llm_extraction and self.llm and self.prompt_template:
                            try:
                                prompt = self.prompt_template.format(
                                    query=query,
                                    content=content_text
                                )
                                extracted = self.llm.generate(prompt=prompt)
                                if extracted and "None" not in extracted and len(extracted.strip()) > 15:
                                    passages = [extracted.strip()]
                            except Exception as llm_err:
                                logger.debug(f"LLM extraction skipped: {llm_err}")

                        # 2. Keyword extraction: the source's own best-matching sentences
                        if not passages and full_text:
                            passages = self._best_passages(full_text, query, qr.subclaim_text or '')

                        cred_score = self.credibility.assess(url)
                        relevant = []
                        for passage in passages:
                            score = self._relevance_score(passage, qr.subclaim_text or query)
                            key = re.sub(r'\W+', ' ', passage.lower()).strip()[:300]
                            if score >= self.min_relevance_score and key not in seen_passages:
                                seen_passages.add(key)
                                relevant.append((score, passage))
                        # A source only consumes a useful-source slot when it yields
                        # at least one claim-relevant passage. Failed/irrelevant pages
                        # leave room for alternate queries and providers.
                        if not relevant:
                            continue
                        accepted_sources += 1
                        # Pass the most claim-relevant source text to debate first.
                        for _, passage in sorted(relevant, key=lambda item: item[0], reverse=True):
                            evidence = Evidence(
                                source_url=url,
                                source_name=content.title or url,
                                passage=passage,
                                retrieved_at=datetime.utcnow().isoformat(),
                                credibility_score=cred_score,
                            )
                            evidence_list.append(evidence)
                            evidence_id_counter += 1

                    except Exception as e:
                        logger.error(f"Error processing {url}: {e}")
                        continue

            emit("evidence", subclaim_index=qi, count=len(evidence_list), sources=[
                {"name": ev.source_name, "url": ev.source_url} for ev in evidence_list[:8]
            ])
            results.append(EvidenceResult(
                subclaim_text=qr.subclaim_text,
                queries=qr.queries,
                evidence=evidence_list,
                total_sources=len(evidence_list),
            ))

        return results

    def _relevance_score(self, passage: str, subclaim: str) -> float:
        """Lightweight semantic proxy: token overlap plus ordered key-phrase match.

        It rejects topical collisions such as atomic "orbitals" for an astronomy
        claim before evidence reaches the debate agents. It is deliberately not a
        truth classifier.
        """
        def terms(value: str) -> set:
            return {w[:6] if len(w) > 6 else w for w in re.findall(r"[a-z0-9]+", value.lower()) if w not in self._STOP and len(w) > 2}
        claim_terms, passage_terms = terms(subclaim), terms(passage)
        if not claim_terms or not passage_terms:
            return 0.0
        overlap_terms = claim_terms & passage_terms
        # Preserve named entities: an "orbital" page is not relevant to an
        # Earth/Sun claim merely because it shares the word "orbit".
        entities = {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9-]+\b", subclaim) if w.lower() not in self._STOP}
        if len(entities) >= 2 and not entities.issubset(passage_terms):
            return 0.0
        if len(claim_terms) >= 3 and len(overlap_terms) < 2:
            return 0.0
        overlap = len(overlap_terms) / len(claim_terms)
        phrase = " ".join(re.findall(r"[a-z0-9]+", subclaim.lower()))
        # Give an ordered phrase a modest boost, but do not allow a generic term
        # such as "orbit" to outweigh entity and multi-term checks above.
        return min(1.0, overlap + (0.15 if phrase and phrase in " ".join(re.findall(r"[a-z0-9]+", passage.lower())) else 0.0))

    _STOP = {
        'is', 'the', 'a', 'an', 'in', 'of', 'for', 'to', 'and', 'what', 'who', 'did', 'was', 'does',
        'his', 'her', 'their', 'that', 'this', 'with', 'by', 'on', 'at', 'as', 'it', 'be', 'were',
        'are', 'from', 'verify', 'which', 'when', 'where', 'how', 'whether', 'has', 'have', 'had',
    }

    def _best_passages(self, text: str, query: str, subclaim: str) -> List[str]:
        """
        Pick the sentences anywhere on the page that share the most keywords with the
        query and subclaim, each extended with the following sentence for context.
        Works on sentences because scraped pages often have no paragraph breaks.
        """
        def stems(t: str) -> set:
            # crude stemming so 'theory' matches 'theoretical'
            return {w[:5] if len(w) > 5 else w for w in re.findall(r'\w+', t.lower()) if w not in self._STOP}

        keywords = stems(f"{query} {subclaim}")
        if not keywords:
            return []
        text = re.sub(r'\[\s*\d+\s*\]', ' ', text)  # drop citation markers like [ 52 ]
        sentences = [x.strip() for x in re.split(r'(?<=[.!?])\s+', text) if x.strip()]
        # skip fragments and unpunctuated blobs (menus, infoboxes)
        candidates = [(i, stems(x)) for i, x in enumerate(sentences) if 30 <= len(x) <= 600]
        if not candidates:
            return []
        # Rare keywords count more: on Einstein's own page "einstein" is everywhere
        # and says little, while "nobel" pinpoints the relevant sentences.
        n = len(candidates)
        idf = {k: math.log((n + 1) / (1 + sum(k in st for _, st in candidates))) for k in keywords}
        scored = []
        for i, st in candidates:
            hits = keywords & st
            if len(hits) >= 2:
                # Leads summarise the key facts (inverted pyramid): small boost near the top
                lead_boost = 1.25 if i < 0.1 * len(sentences) else 1.0
                scored.append((sum(idf[k] for k in hits) * lead_boost, i))
        scored.sort(key=lambda x: (-x[0], x[1]))

        passages, used = [], set()
        for _, i in scored:
            if len(passages) >= self.passages_per_page:
                break
            if i in used:
                continue
            passage, j = sentences[i], i + 1
            used.add(i)
            while j < len(sentences) and len(passage) + len(sentences[j]) < self.passage_chars and len(sentences[j]) <= 600:
                passage += " " + sentences[j]
                used.add(j)
                j += 1
            passages.append(passage[: self.passage_chars])
        return passages

    def _search_web(self, query: str, dataset: str = "general") -> List[str]:
        """
        Search Wikipedia and web search sources for a query.
        """
        results = []
        # Search the wider web first; encyclopedia hits remain a useful diverse
        # supplement rather than monopolising the limited result budget.
        try:
            from ddgs import DDGS
            # DDGS may otherwise wait far longer than a serverless request can
            # stay open when a provider is degraded.
            with DDGS(timeout=self.search_timeout) as ddgs:
                ddg_res = list(ddgs.text(query, max_results=self.max_results))
                for item in ddg_res:
                    href = item.get('href')
                    if href and href not in results:
                        results.append(href)
        except Exception as ddg_err:
            logger.warning(f"DDG search fallback error: {ddg_err}")
        for url in self._search_wikipedia(query):
            if url not in results:
                results.append(url)
        return results[:self.max_results]

    def _search_wikipedia(self, query: str) -> List[str]:
        """Search Wikipedia with a REST fallback for busy Action API nodes."""
        clean_query = query.replace(" site:wikipedia.org", "").strip()
        headers = {"User-Agent": "VeriLens/1.0 (public fact-checking service)", "Accept": "application/json"}
        results = []
        try:
            url = "https://en.wikipedia.org/w/api.php"
            params = {
                "action": "query",
                "list": "search",
                "srsearch": clean_query,
                "format": "json",
                "srlimit": self.max_results
            }
            response = requests.get(url, params=params, headers=headers, timeout=self.search_timeout)
            response.raise_for_status()
            data = response.json()
            if "query" in data and "search" in data["query"]:
                for item in data["query"]["search"]:
                    title = item["title"].replace(" ", "_")
                    results.append(f"https://en.wikipedia.org/wiki/{title}")
        except Exception as e:
            logger.warning(f"Wikipedia Action API search failed: {e}")

        if len(results) < self.max_results:
            try:
                response = requests.get(
                    "https://en.wikipedia.org/w/rest.php/v1/search/page",
                    params={"q": clean_query, "limit": self.max_results}, headers=headers, timeout=self.search_timeout,
                )
                response.raise_for_status()
                for item in response.json().get("pages", []):
                    key = item.get("key") or item.get("title", "").replace(" ", "_")
                    if key:
                        page_url = f"https://en.wikipedia.org/wiki/{key}"
                        if page_url not in results:
                            results.append(page_url)
            except Exception as e:
                logger.error(f"Wikipedia REST search fallback failed: {e}")

        return results

    
