"""
Verifier module for BDH-Claude Wrapper.

Verifies AI outputs for hallucinations, errors, and inconsistencies
to improve reliability and reduce false information.
"""

import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum

from claude_bdh_wrapper.utils.code_executor import CodeExecutor


class VerificationStatus(Enum):
    """Verification result status."""
    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class Issue:
    """A verification issue found."""
    severity: str  # low, medium, high, critical
    category: str  # hallucination, code_error, factual, logic, style
    description: str
    location: Optional[str] = None
    suggestion: Optional[str] = None
    
    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "category": self.category,
            "description": self.description,
            "location": self.location,
            "suggestion": self.suggestion
        }


@dataclass
class VerificationResult:
    """Result of output verification."""
    status: VerificationStatus
    confidence: float  # 0-1 confidence in the verification
    issues: List[Issue] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    verified_content: Optional[str] = None  # Corrected content if available
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def passed(self) -> bool:
        return self.status == VerificationStatus.PASSED
    
    @property
    def issue_count(self) -> int:
        return len(self.issues)
    
    @property
    def critical_issues(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "critical"]
    
    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "confidence": self.confidence,
            "issues": [i.to_dict() for i in self.issues],
            "suggestions": self.suggestions
        }


class Verifier:
    """
    Verifies AI outputs for quality and accuracy.
    
    Checks for:
    - Code errors and invalid syntax
    - Potential hallucinations (invented APIs, functions, etc.)
    - Logical inconsistencies
    - Factual claims that need verification
    - Style and best practice violations
    """
    
    # Known invalid or suspicious patterns
    HALLUCINATION_PATTERNS = [
        # Made-up Python APIs
        (r'import\s+(?:magiclib|supermodule|autofix)\b', "Potentially invented module"),
        (r'from\s+(?:future|magic)\s+import', "Suspicious import statement"),
        
        # Nonsensical function calls
        (r'\.(?:automagic|selffix|autoresolve)\s*\(', "Potentially invented method"),
        
        # Unlikely version numbers
        (r'version\s*[=:]\s*["\']?(\d{2,}\.\d{2,})', "Unusually high version number"),
        
        # Placeholder content
        (r'\.\.\.\s*\#\s*(?:rest|more|continue)', "Incomplete code with placeholder"),
        (r'<your[_\s]?\w+\s*here>', "Unfilled placeholder"),
        (r'\[TODO\]|\[PLACEHOLDER\]', "Contains placeholder markers"),
    ]
    
    # Common code error patterns
    CODE_ERROR_PATTERNS = {
        'python': [
            (r'^\s*print\s+[^(]', "Python 2 style print statement"),
            (r'except\s*:', "Bare except clause"),
            (r'== None|!= None', "Should use 'is None' or 'is not None'"),
            (r'type\s*\(\s*\w+\s*\)\s*==', "Should use isinstance()"),
            (r'import\s+\*', "Wildcard import"),
        ],
        'javascript': [
            (r'var\s+', "Use 'const' or 'let' instead of 'var'"),
            (r'==\s*(?:null|undefined)', "Use === for strict comparison"),
            (r'new\s+Array\s*\(\s*\)', "Use [] instead of new Array()"),
        ]
    }
    
    # Confidence keywords
    UNCERTAINTY_MARKERS = [
        r'\b(?:might|maybe|possibly|perhaps|probably|could be|i think|i believe)\b',
        r'\b(?:not sure|uncertain|unclear|unknown)\b',
        r'\[UNCERTAIN\]|\[NEEDS_VERIFICATION\]'
    ]
    
    def __init__(
        self,
        claude_client=None,
        use_claude: bool = True,
        strict_mode: bool = False,
        code_executor: Optional[CodeExecutor] = None,
    ):
        """
        Initialize the verifier.
        
        Args:
            claude_client: Optional Claude client for verification
            use_claude: Whether to use Claude for verification
            strict_mode: Enable stricter verification checks
        """
        self.claude_client = claude_client
        self.use_claude = use_claude and claude_client is not None
        self.strict_mode = strict_mode
        self.code_executor = code_executor or CodeExecutor(timeout=10, max_output_size=5000)
    
    def verify(
        self,
        output: str,
        original_command: Optional[str] = None,
        context: Optional[str] = None,
        output_type: str = "general"  # general, code, factual
    ) -> VerificationResult:
        """
        Verify an output for issues.
        
        Args:
            output: The output to verify
            original_command: Original user command for context
            context: Additional context
            output_type: Type of output being verified
            
        Returns:
            VerificationResult with issues and status
        """
        issues = []
        suggestions = []
        
        # Run pattern-based checks
        pattern_issues = self._check_patterns(output, output_type)
        issues.extend(pattern_issues)
        
        # Check for code-specific issues
        if output_type == "code" or self._contains_code(output):
            code_issues = self._check_code(output)
            issues.extend(code_issues)
        
        # Check for uncertainty markers
        uncertainty_issues = self._check_uncertainty(output)
        issues.extend(uncertainty_issues)
        
        # Check for consistency with context
        if context:
            consistency_issues = self._check_consistency(output, context)
            issues.extend(consistency_issues)
        
        # Use Claude for deeper verification
        if self.use_claude and self.claude_client:
            claude_result = self._verify_with_claude(
                output, original_command, context, output_type
            )
            if claude_result:
                issues.extend(claude_result.get("issues", []))
                suggestions.extend(claude_result.get("suggestions", []))

        issues = self._deduplicate_issues(issues)
        
        # Determine status
        status = self._determine_status(issues)
        
        # Calculate confidence
        confidence = self._calculate_confidence(issues, output)
        
        return VerificationResult(
            status=status,
            confidence=confidence,
            issues=issues,
            suggestions=suggestions,
            metadata={
                "output_type": output_type,
                "output_length": len(output),
                "checks_performed": ["patterns", "code", "syntax_security", "uncertainty", "consistency"]
            }
        )
    
    def _check_patterns(self, output: str, output_type: str) -> List[Issue]:
        """Check for hallucination patterns."""
        issues = []
        
        for pattern, description in self.HALLUCINATION_PATTERNS:
            matches = re.finditer(pattern, output, re.IGNORECASE)
            for match in matches:
                issues.append(Issue(
                    severity="medium",
                    category="hallucination",
                    description=description,
                    location=match.group(0)[:50]
                ))
        
        return issues
    
    def _check_code(self, output: str) -> List[Issue]:
        """Check code for common errors."""
        issues = []
        
        # Detect language
        language = self._detect_language(output)
        
        if language in self.CODE_ERROR_PATTERNS:
            for pattern, description in self.CODE_ERROR_PATTERNS[language]:
                matches = re.finditer(pattern, output, re.MULTILINE)
                for match in matches:
                    issues.append(Issue(
                        severity="low" if "style" in description.lower() else "medium",
                        category="code_error",
                        description=description,
                        location=match.group(0)[:50]
                    ))
        
        # Check extracted code blocks with language-aware syntax + safety checks
        code_blocks = self._extract_code_blocks(output)
        for lang, code in code_blocks:
            normalized = self.code_executor.normalize_language(lang) or self.code_executor.detect_language(code)

            policy_violations = self.code_executor.check_safety(code, normalized)
            for violation in policy_violations:
                issues.append(Issue(
                    severity="high",
                    category="security",
                    description=f"Unsafe code pattern in {normalized} block: {violation}",
                ))

            is_valid, error_message = self.code_executor.validate_syntax(code, normalized)
            if not is_valid:
                issues.append(Issue(
                    severity="high",
                    category="code_error",
                    description=f"{normalized} syntax/validation error: {error_message}",
                ))
        
        return issues
    
    def _check_uncertainty(self, output: str) -> List[Issue]:
        """Check for uncertainty markers."""
        issues = []
        
        for pattern in self.UNCERTAINTY_MARKERS:
            matches = re.findall(pattern, output, re.IGNORECASE)
            if matches:
                issues.append(Issue(
                    severity="low",
                    category="uncertainty",
                    description=f"Contains uncertainty marker: {matches[0]}",
                    suggestion="Verify this information independently"
                ))
        
        return issues
    
    def _check_consistency(self, output: str, context: str) -> List[Issue]:
        """Check for consistency with provided context."""
        issues = []
        
        # Simple check: look for contradictions
        # This is a basic implementation; Claude verification is more thorough
        
        output_lower = output.lower()
        context_lower = context.lower()
        
        # Check for negation of context claims
        negation_patterns = [
            (r'is not', r'is'),
            (r'does not', r'does'),
            (r'cannot', r'can'),
            (r"doesn't", r'does'),
            (r"isn't", r'is')
        ]
        
        for neg, pos in negation_patterns:
            if re.search(neg, output_lower) and re.search(pos, context_lower):
                # Potential contradiction - flag for review
                issues.append(Issue(
                    severity="low",
                    category="consistency",
                    description="Potential contradiction with prior context",
                    suggestion="Review for consistency with previous statements"
                ))
                break
        
        return issues
    
    def _verify_with_claude(
        self,
        output: str,
        original_command: Optional[str],
        context: Optional[str],
        output_type: str
    ) -> Optional[Dict]:
        """Use Claude for verification."""
        if not self.claude_client:
            return None
        
        prompt = f"""Verify this output for:
1. Hallucinations (invented APIs, functions, facts)
2. Code errors (if code is present)
3. Logical inconsistencies
4. Factual accuracy

Output to verify:
```
{output[:3000]}
```

{"Original request: " + original_command[:200] if original_command else ""}

Respond with JSON:
{{
    "status": "passed|needs_review|failed",
    "issues": [
        {{"severity": "low|medium|high", "category": "category", "description": "issue"}}
    ],
    "suggestions": ["suggestion1", "suggestion2"]
}}"""
        
        try:
            result = self.claude_client.call_for_json(
                prompt,
                context=context,
                task_type="verify",
                default=None
            )
            
            if result and isinstance(result, dict):
                # Convert issues to Issue objects
                issues = []
                for issue_data in result.get("issues", []):
                    if isinstance(issue_data, dict):
                        issues.append(Issue(
                            severity=issue_data.get("severity", "medium"),
                            category=issue_data.get("category", "general"),
                            description=issue_data.get("description", "Unknown issue")
                        ))
                
                return {
                    "issues": issues,
                    "suggestions": result.get("suggestions", [])
                }
        except Exception:
            pass
        
        return None
    
    def _determine_status(self, issues: List[Issue]) -> VerificationStatus:
        """Determine overall verification status."""
        if not issues:
            return VerificationStatus.PASSED
        
        severity_counts = {}
        for issue in issues:
            severity_counts[issue.severity] = severity_counts.get(issue.severity, 0) + 1
        
        if severity_counts.get("critical", 0) > 0:
            return VerificationStatus.FAILED
        if severity_counts.get("high", 0) > 0:
            return VerificationStatus.NEEDS_REVIEW
        if severity_counts.get("medium", 0) > 2:
            return VerificationStatus.NEEDS_REVIEW
        
        return VerificationStatus.PASSED
    
    def _calculate_confidence(self, issues: List[Issue], output: str) -> float:
        """Calculate confidence score for the output."""
        base_confidence = 1.0
        
        # Reduce for each issue
        for issue in issues:
            if issue.severity == "critical":
                base_confidence -= 0.3
            elif issue.severity == "high":
                base_confidence -= 0.15
            elif issue.severity == "medium":
                base_confidence -= 0.05
            elif issue.severity == "low":
                base_confidence -= 0.02
        
        # Reduce for very short or very long outputs
        if len(output) < 50:
            base_confidence -= 0.1
        if len(output) > 10000:
            base_confidence -= 0.05
        
        return max(0.0, min(1.0, base_confidence))
    
    def _contains_code(self, text: str) -> bool:
        """Check if text contains code."""
        code_indicators = [
            r'```',
            r'def\s+\w+\s*\(',
            r'function\s+\w+\s*\(',
            r'class\s+\w+',
            r'import\s+\w+',
            r'const\s+\w+\s*='
        ]
        
        for pattern in code_indicators:
            if re.search(pattern, text):
                return True
        
        return False
    
    def _detect_language(self, text: str) -> str:
        """Detect programming language in text."""
        patterns = {
            'python': [r'def\s+\w+', r'import\s+\w+', r'from\s+\w+\s+import'],
            'javascript': [r'const\s+\w+', r'let\s+\w+', r'function\s+\w+', r'=>'],
            'java': [r'public\s+class', r'private\s+\w+', r'void\s+\w+\('],
            'cpp': [r'#include\s*<', r'int\s+main\s*\(', r'std::'],
            'rust': [r'fn\s+\w+', r'let\s+mut', r'impl\s+']
        }
        
        scores = {}
        for lang, lang_patterns in patterns.items():
            score = sum(1 for p in lang_patterns if re.search(p, text))
            if score > 0:
                scores[lang] = score
        
        if scores:
            return max(scores, key=scores.get)
        
        return "unknown"
    
    def _extract_code_blocks(self, text: str) -> List[Tuple[str, str]]:
        """Extract code blocks from text."""
        pattern = r'```([\w#+.\-]*)\n(.*?)```'
        matches = re.findall(pattern, text, re.DOTALL)
        
        results = []
        for lang, code in matches:
            if not lang:
                lang = self._detect_language(code)
            results.append((lang.lower(), code.strip()))
        
        return results

    def _deduplicate_issues(self, issues: List[Issue]) -> List[Issue]:
        """Deduplicate issues with same severity/category/description/location."""
        seen = set()
        unique = []
        for issue in issues:
            key = (issue.severity, issue.category, issue.description, issue.location)
            if key in seen:
                continue
            seen.add(key)
            unique.append(issue)
        return unique
    
    def _check_python_syntax(self, code: str) -> Optional[str]:
        """Check Python code for syntax errors."""
        try:
            compile(code, '<string>', 'exec')
            return None
        except SyntaxError as e:
            return f"Line {e.lineno}: {e.msg}"
    
    def get_summary(self, result: VerificationResult) -> str:
        """Get a human-readable summary of verification."""
        lines = [f"Verification Status: {result.status.value.upper()}"]
        lines.append(f"Confidence: {result.confidence:.1%}")
        
        if result.issues:
            lines.append(f"\nIssues Found: {len(result.issues)}")
            for issue in result.issues[:5]:
                lines.append(f"  [{issue.severity.upper()}] {issue.category}: {issue.description}")
            if len(result.issues) > 5:
                lines.append(f"  ... and {len(result.issues) - 5} more")
        
        if result.suggestions:
            lines.append("\nSuggestions:")
            for suggestion in result.suggestions[:3]:
                lines.append(f"  - {suggestion}")
        
        return "\n".join(lines)
