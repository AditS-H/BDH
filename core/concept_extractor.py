"""
Concept Extractor for BDH-Claude Wrapper.

Extracts concepts, entities, and relationships from text
for updating the memory graph.
"""

import re
from typing import List, Tuple, Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class ExtractedConcept:
    """An extracted concept."""
    text: str
    concept_type: str  # keyword, entity, code, technical, general
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedRelation:
    """An extracted relationship between concepts."""
    source: str
    target: str
    relation_type: str  # related_to, depends_on, part_of, uses, causes, etc.
    confidence: float = 1.0


@dataclass 
class ExtractionResult:
    """Result of concept extraction."""
    concepts: List[ExtractedConcept]
    relations: List[ExtractedRelation]
    raw_keywords: List[str]
    entities: List[Dict[str, str]]


class ConceptExtractor:
    """
    Extracts concepts and relationships from text.
    
    Uses a combination of:
    - Pattern matching for code elements
    - Keyword extraction
    - Named entity recognition (simple patterns)
    - Claude API for complex extraction (optional)
    """
    
    # Code-related patterns
    CODE_PATTERNS = {
        'function': r'\b(?:def|function|func|fn)\s+(\w+)',
        'class': r'\b(?:class|struct|interface)\s+(\w+)',
        'variable': r'\b(?:let|const|var|val)\s+(\w+)',
        'import': r'\b(?:import|from|require|include)\s+["\']?(\w+)',
        'decorator': r'@(\w+)',
        'type': r':\s*(\w+)(?:\s*[=\)])',
    }
    
    # Technical term patterns
    TECH_PATTERNS = {
        'api': r'\b(\w+(?:API|Api|api))\b',
        'database': r'\b(SQL|NoSQL|MongoDB|PostgreSQL|MySQL|Redis|DynamoDB)\b',
        'framework': r'\b(React|Angular|Vue|Django|Flask|FastAPI|Express|Spring)\b',
        'language': r'\b(Python|JavaScript|TypeScript|Rust|Go|Java|C\+\+|Ruby)\b',
        'tool': r'\b(Docker|Kubernetes|Git|AWS|Azure|GCP|CI/CD)\b',
    }
    
    # Relation indicators
    RELATION_PATTERNS = {
        'depends_on': [r'depends on', r'requires', r'needs', r'uses'],
        'part_of': [r'part of', r'belongs to', r'within', r'inside'],
        'causes': [r'causes', r'leads to', r'results in', r'triggers'],
        'implements': [r'implements', r'extends', r'inherits'],
        'calls': [r'calls', r'invokes', r'executes'],
    }
    
    # Stop words to filter
    STOP_WORDS = {
        'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
        'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
        'should', 'may', 'might', 'must', 'shall', 'can', 'need', 'dare',
        'ought', 'used', 'to', 'of', 'in', 'for', 'on', 'with', 'at', 'by',
        'from', 'as', 'into', 'through', 'during', 'before', 'after', 'above',
        'below', 'between', 'under', 'again', 'further', 'then', 'once',
        'here', 'there', 'when', 'where', 'why', 'how', 'all', 'each',
        'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor', 'not',
        'only', 'own', 'same', 'so', 'than', 'too', 'very', 'just', 'and',
        'but', 'if', 'or', 'because', 'until', 'while', 'this', 'that',
        'these', 'those', 'what', 'which', 'who', 'whom', 'it', 'its',
        'i', 'me', 'my', 'myself', 'we', 'our', 'ours', 'ourselves', 'you',
        'your', 'yours', 'yourself', 'yourselves', 'he', 'him', 'his',
        'himself', 'she', 'her', 'hers', 'herself', 'they', 'them', 'their'
    }
    
    def __init__(self, claude_client=None, use_claude: bool = False):
        """
        Initialize the concept extractor.
        
        Args:
            claude_client: Optional Claude client for advanced extraction
            use_claude: Whether to use Claude for extraction
        """
        self.claude_client = claude_client
        self.use_claude = use_claude and claude_client is not None
    
    def extract(self, text: str, context: Optional[str] = None) -> ExtractionResult:
        """
        Extract concepts and relations from text.
        
        Args:
            text: Text to extract from
            context: Optional context for better extraction
            
        Returns:
            ExtractionResult with concepts and relations
        """
        concepts = []
        relations = []
        raw_keywords = []
        entities = []
        
        # Extract code elements
        code_concepts = self._extract_code_elements(text)
        concepts.extend(code_concepts)
        
        # Extract technical terms
        tech_concepts = self._extract_technical_terms(text)
        concepts.extend(tech_concepts)
        
        # Extract keywords
        keywords = self._extract_keywords(text)
        raw_keywords.extend(keywords)
        
        # Convert keywords to concepts
        for kw in keywords:
            if not any(c.text.lower() == kw.lower() for c in concepts):
                concepts.append(ExtractedConcept(
                    text=kw,
                    concept_type="keyword",
                    confidence=0.7
                ))
        
        # Extract simple entities
        extracted_entities = self._extract_entities(text)
        entities.extend(extracted_entities)
        for ent in extracted_entities:
            concepts.append(ExtractedConcept(
                text=ent["name"],
                concept_type="entity",
                confidence=0.8,
                metadata={"entity_type": ent["type"]}
            ))
        
        # Extract relations
        relations = self._extract_relations(text, [c.text for c in concepts])
        
        # Use Claude for advanced extraction if enabled
        if self.use_claude and self.claude_client:
            claude_result = self._extract_with_claude(text, context)
            if claude_result:
                # Merge Claude results
                for c in claude_result.get("concepts", []):
                    if not any(existing.text.lower() == c.lower() for existing in concepts):
                        concepts.append(ExtractedConcept(
                            text=c,
                            concept_type="claude_extracted",
                            confidence=0.9
                        ))
                
                for r in claude_result.get("relations", []):
                    if len(r) >= 3:
                        relations.append(ExtractedRelation(
                            source=r[0],
                            target=r[1],
                            relation_type=r[2],
                            confidence=0.9
                        ))
        
        # Deduplicate concepts
        seen = set()
        unique_concepts = []
        for c in concepts:
            key = c.text.lower()
            if key not in seen and len(key) > 1:
                seen.add(key)
                unique_concepts.append(c)
        
        return ExtractionResult(
            concepts=unique_concepts,
            relations=relations,
            raw_keywords=raw_keywords,
            entities=entities
        )
    
    def _extract_code_elements(self, text: str) -> List[ExtractedConcept]:
        """Extract code-related concepts."""
        concepts = []
        
        for element_type, pattern in self.CODE_PATTERNS.items():
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if isinstance(match, tuple):
                    match = match[0]
                if match and len(match) > 1:
                    concepts.append(ExtractedConcept(
                        text=match,
                        concept_type="code",
                        confidence=0.95,
                        metadata={"code_type": element_type}
                    ))
        
        return concepts
    
    def _extract_technical_terms(self, text: str) -> List[ExtractedConcept]:
        """Extract technical terminology."""
        concepts = []
        
        for term_type, pattern in self.TECH_PATTERNS.items():
            matches = re.findall(pattern, text)
            for match in matches:
                concepts.append(ExtractedConcept(
                    text=match,
                    concept_type="technical",
                    confidence=0.9,
                    metadata={"tech_type": term_type}
                ))
        
        return concepts
    
    def _extract_keywords(self, text: str, min_length: int = 3, max_keywords: int = 30) -> List[str]:
        """Extract keywords from text."""
        # Tokenize
        words = re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', text)
        
        # Filter
        keywords = []
        word_freq = {}
        
        for word in words:
            lower = word.lower()
            if (len(word) >= min_length and 
                lower not in self.STOP_WORDS and
                not word.isdigit()):
                word_freq[word] = word_freq.get(word, 0) + 1
        
        # Sort by frequency
        sorted_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)
        
        # Take top keywords
        for word, freq in sorted_words[:max_keywords]:
            keywords.append(word)
        
        return keywords
    
    def _extract_entities(self, text: str) -> List[Dict[str, str]]:
        """Extract simple named entities."""
        entities = []
        
        # CamelCase names (likely class/function names)
        camel_case = re.findall(r'\b([A-Z][a-z]+(?:[A-Z][a-z]+)+)\b', text)
        for match in camel_case:
            entities.append({"name": match, "type": "identifier"})
        
        # UPPER_CASE_CONSTANTS
        constants = re.findall(r'\b([A-Z][A-Z0-9_]+)\b', text)
        for match in constants:
            if len(match) > 2:
                entities.append({"name": match, "type": "constant"})
        
        # URLs
        urls = re.findall(r'https?://[^\s<>"{}|\\^`\[\]]+', text)
        for url in urls:
            entities.append({"name": url, "type": "url"})
        
        # File paths
        paths = re.findall(r'[./\\]?(?:\w+[/\\])+\w+\.\w+', text)
        for path in paths:
            entities.append({"name": path, "type": "path"})
        
        return entities
    
    def _extract_relations(
        self,
        text: str,
        concepts: List[str]
    ) -> List[ExtractedRelation]:
        """Extract relationships between concepts."""
        relations = []
        text_lower = text.lower()
        
        # Check for explicit relation patterns
        for rel_type, patterns in self.RELATION_PATTERNS.items():
            for pattern in patterns:
                matches = re.finditer(pattern, text_lower)
                for match in matches:
                    # Find concepts near the match
                    start = max(0, match.start() - 100)
                    end = min(len(text), match.end() + 100)
                    context = text[start:end].lower()
                    
                    # Find source and target concepts
                    found_concepts = []
                    for concept in concepts:
                        if concept.lower() in context:
                            pos = context.find(concept.lower())
                            found_concepts.append((concept, pos))
                    
                    # Sort by position
                    found_concepts.sort(key=lambda x: x[1])
                    
                    # Create relations between adjacent concepts
                    for i in range(len(found_concepts) - 1):
                        src, _ = found_concepts[i]
                        tgt, _ = found_concepts[i + 1]
                        relations.append(ExtractedRelation(
                            source=src,
                            target=tgt,
                            relation_type=rel_type,
                            confidence=0.7
                        ))
        
        # Create co-occurrence relations for concepts in same sentence
        sentences = re.split(r'[.!?\n]', text)
        for sentence in sentences:
            sentence_lower = sentence.lower()
            concepts_in_sentence = [
                c for c in concepts
                if c.lower() in sentence_lower
            ]
            
            for i, c1 in enumerate(concepts_in_sentence):
                for c2 in concepts_in_sentence[i+1:]:
                    relations.append(ExtractedRelation(
                        source=c1,
                        target=c2,
                        relation_type="co_occurs",
                        confidence=0.5
                    ))
        
        return relations
    
    def _extract_with_claude(
        self,
        text: str,
        context: Optional[str] = None
    ) -> Optional[Dict]:
        """Use Claude for advanced concept extraction."""
        if not self.claude_client:
            return None
        
        try:
            result = self.claude_client.call_for_json(
                text,
                context=context,
                task_type="extract_concepts",
                default=None
            )
            return result
        except Exception:
            return None
    
    def summarize_extraction(self, result: ExtractionResult) -> str:
        """Create a human-readable summary of extraction."""
        lines = [f"Extracted {len(result.concepts)} concepts:"]
        
        # Group by type
        by_type = {}
        for c in result.concepts:
            by_type.setdefault(c.concept_type, []).append(c.text)
        
        for ctype, concepts in by_type.items():
            lines.append(f"  {ctype}: {', '.join(concepts[:10])}")
            if len(concepts) > 10:
                lines.append(f"    ... and {len(concepts) - 10} more")
        
        if result.relations:
            lines.append(f"\nExtracted {len(result.relations)} relations:")
            for rel in result.relations[:5]:
                lines.append(f"  {rel.source} --[{rel.relation_type}]--> {rel.target}")
            if len(result.relations) > 5:
                lines.append(f"  ... and {len(result.relations) - 5} more")
        
        return "\n".join(lines)
