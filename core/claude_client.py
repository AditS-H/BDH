"""
Claude API Client for BDH-Claude Wrapper.

Handles all communication with the Anthropic Claude API,
including prompt construction, response parsing, and error handling.
"""

import os
import time
import asyncio
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass, field
import json

try:
    from anthropic import Anthropic, AsyncAnthropic, APIError, RateLimitError, APIConnectionError
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    Anthropic = None
    AsyncAnthropic = None
    APIError = Exception
    RateLimitError = Exception
    APIConnectionError = Exception


@dataclass
class Message:
    """Represents a conversation message."""
    role: str  # "user" or "assistant"
    content: str
    
    def to_dict(self) -> dict:
        return {"role": self.role, "content": self.content}


@dataclass
class APIResponse:
    """Response from Claude API."""
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    stop_reason: str
    latency: float
    success: bool = True
    error: Optional[str] = None
    
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class ClaudeClient:
    """
    Claude API client with BDH-aware prompting.
    
    Features:
    - Structured prompts with state injection
    - Retry logic with exponential backoff
    - Token tracking and cost estimation
    - Streaming support
    - Conversation history management
    """
    
    # System prompt template for BDH-style reasoning
    BDH_SYSTEM_PROMPT = """You are an advanced AI assistant integrated with a Baby Dragon Hatchling (BDH) inspired memory system. This system maintains a persistent knowledge graph that tracks concepts, relationships, and context across conversations.

Key behaviors:
1. **Graph-Aware Reasoning**: When provided with "Prior Knowledge State", use it to maintain context continuity. Reference relevant prior concepts and build upon established knowledge.

2. **Structured Output**: When asked to decompose tasks or extract concepts, provide clean, parseable outputs (JSON when requested).

3. **Hallucination Prevention**: 
   - If uncertain, acknowledge uncertainty explicitly
   - Ground responses in provided context when available
   - For code: prefer well-known patterns and verified APIs
   - Flag speculative content with markers like "[UNCERTAIN]" or "[NEEDS_VERIFICATION]"

4. **Hebbian Connection Building**: Explicitly note relationships between concepts to help the memory system build stronger connections.

5. **Incremental Progress**: For complex tasks, break down into verifiable steps and track progress clearly.

Current session context will be provided in user messages when available."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 4096,
        temperature: float = 0.7,
        max_retries: int = 3,
        timeout: int = 120
    ):
        """
        Initialize the Claude client.
        
        Args:
            api_key: Anthropic API key (uses env var if not provided)
            model: Model name to use
            max_tokens: Maximum tokens in response
            temperature: Sampling temperature
            max_retries: Maximum retry attempts
            timeout: Request timeout in seconds
        """
        if not ANTHROPIC_AVAILABLE:
            raise ImportError("anthropic package not installed. Run: pip install anthropic")
        
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not set")
        
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.max_retries = max_retries
        self.timeout = timeout
        
        self.client = Anthropic(api_key=self.api_key)
        self.async_client = AsyncAnthropic(api_key=self.api_key) if AsyncAnthropic else None
        
        # Conversation history
        self.messages: List[Message] = []
        
        # Statistics
        self.stats = {
            "total_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_latency": 0,
            "errors": 0
        }
    
    def _build_prompt_with_context(
        self,
        prompt: str,
        context: Optional[str] = None,
        task_type: Optional[str] = None
    ) -> str:
        """
        Build a prompt with BDH context injection.
        
        Args:
            prompt: User's prompt
            context: State context from memory graph
            task_type: Type of task (decompose, verify, generate, etc.)
            
        Returns:
            Formatted prompt with context
        """
        parts = []
        
        # Add context if available
        if context and context.strip():
            parts.append("---\n## Session Context\n")
            parts.append(context)
            parts.append("\n---\n")
        
        # Add task-specific instructions
        if task_type == "decompose":
            parts.append("""
Please break down the following command into clear, actionable subtasks.
Output as a JSON array of strings, each representing one subtask.
Example: ["Research the topic", "Create outline", "Write first draft"]

""")
        elif task_type == "verify":
            parts.append("""
Please verify the following output for:
1. Factual accuracy
2. Potential hallucinations (invented APIs, functions, or facts)
3. Code correctness (if applicable)
4. Logical consistency

Provide:
- A verification status: PASSED, NEEDS_REVIEW, or FAILED
- List of issues found (if any)
- Suggested corrections (if needed)

""")
        elif task_type == "extract_concepts":
            parts.append("""
Extract key concepts, entities, and relationships from the following text.
Output as JSON with format:
{
    "concepts": ["concept1", "concept2", ...],
    "entities": [{"name": "...", "type": "person|place|tech|code|..."}],
    "relations": [["source", "target", "relation_type"], ...]
}

""")
        
        # Add the actual prompt
        parts.append(prompt)
        
        return "".join(parts)

    def _build_messages(self, full_prompt: str, include_history: bool) -> List[Dict[str, str]]:
        """Build Claude message payload."""
        messages: List[Dict[str, str]] = []
        if include_history:
            messages.extend([m.to_dict() for m in self.messages[-10:]])
        messages.append({"role": "user", "content": full_prompt})
        return messages

    def _record_success(self, response: APIResponse, prompt: str):
        """Record successful call metrics/history."""
        self.stats["total_calls"] += 1
        self.stats["total_input_tokens"] += response.input_tokens
        self.stats["total_output_tokens"] += response.output_tokens
        self.stats["total_latency"] += response.latency
        self.messages.append(Message("user", prompt))
        self.messages.append(Message("assistant", response.content))
    
    def call(
        self,
        prompt: str,
        context: Optional[str] = None,
        task_type: Optional[str] = None,
        system_prompt: Optional[str] = None,
        include_history: bool = False,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None
    ) -> APIResponse:
        """
        Make a call to Claude API.
        
        Args:
            prompt: User prompt
            context: BDH context to inject
            task_type: Type of task for specialized prompting
            system_prompt: Override system prompt
            include_history: Include conversation history
            max_tokens: Override max tokens
            temperature: Override temperature
            
        Returns:
            APIResponse object
        """
        # Build the full prompt
        full_prompt = self._build_prompt_with_context(prompt, context, task_type)
        
        # Build messages list
        messages = self._build_messages(full_prompt, include_history)
        
        # API call with retries
        last_error = None
        for attempt in range(self.max_retries):
            try:
                start_time = time.time()
                
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens or self.max_tokens,
                    temperature=temperature if temperature is not None else self.temperature,
                    system=system_prompt or self.BDH_SYSTEM_PROMPT,
                    messages=messages
                )
                
                latency = time.time() - start_time
                
                # Extract response content
                content = response.content[0].text if response.content else ""
                
                # Build response object
                api_response = APIResponse(
                    content=content,
                    model=response.model,
                    input_tokens=response.usage.input_tokens,
                    output_tokens=response.usage.output_tokens,
                    stop_reason=response.stop_reason,
                    latency=latency
                )
                
                self._record_success(api_response, prompt)
                
                return api_response
                
            except RateLimitError as e:
                last_error = str(e)
                wait_time = (2 ** attempt) * 1  # Exponential backoff
                time.sleep(wait_time)
                
            except APIConnectionError as e:
                last_error = str(e)
                wait_time = (2 ** attempt) * 0.5
                time.sleep(wait_time)
                
            except APIError as e:
                last_error = str(e)
                self.stats["errors"] += 1
                break
                
            except Exception as e:
                last_error = str(e)
                self.stats["errors"] += 1
                break
        
        # Return error response
        self.stats["errors"] += 1
        return APIResponse(
            content="",
            model=self.model,
            input_tokens=0,
            output_tokens=0,
            stop_reason="error",
            latency=0,
            success=False,
            error=last_error
        )

    async def acall(
        self,
        prompt: str,
        context: Optional[str] = None,
        task_type: Optional[str] = None,
        system_prompt: Optional[str] = None,
        include_history: bool = False,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> APIResponse:
        """
        Async API call.

        Falls back to thread-wrapped sync calls if async client is unavailable.
        """
        if not self.async_client:
            return await asyncio.to_thread(
                self.call,
                prompt,
                context,
                task_type,
                system_prompt,
                include_history,
                max_tokens,
                temperature,
            )

        full_prompt = self._build_prompt_with_context(prompt, context, task_type)
        messages = self._build_messages(full_prompt, include_history)

        last_error = None
        for attempt in range(self.max_retries):
            try:
                start_time = time.time()
                response = await self.async_client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens or self.max_tokens,
                    temperature=temperature if temperature is not None else self.temperature,
                    system=system_prompt or self.BDH_SYSTEM_PROMPT,
                    messages=messages,
                )
                latency = time.time() - start_time
                content = response.content[0].text if response.content else ""
                api_response = APIResponse(
                    content=content,
                    model=response.model,
                    input_tokens=response.usage.input_tokens,
                    output_tokens=response.usage.output_tokens,
                    stop_reason=response.stop_reason,
                    latency=latency,
                )
                self._record_success(api_response, prompt)
                return api_response
            except RateLimitError as error:
                last_error = str(error)
                await asyncio.sleep((2**attempt) * 1.0)
            except APIConnectionError as error:
                last_error = str(error)
                await asyncio.sleep((2**attempt) * 0.5)
            except APIError as error:
                last_error = str(error)
                self.stats["errors"] += 1
                break
            except Exception as error:
                last_error = str(error)
                self.stats["errors"] += 1
                break

        self.stats["errors"] += 1
        return APIResponse(
            content="",
            model=self.model,
            input_tokens=0,
            output_tokens=0,
            stop_reason="error",
            latency=0,
            success=False,
            error=last_error,
        )
    
    def call_for_json(
        self,
        prompt: str,
        context: Optional[str] = None,
        task_type: Optional[str] = None,
        default: Any = None
    ) -> Any:
        """
        Make a call expecting JSON response.
        
        Args:
            prompt: User prompt
            context: BDH context
            task_type: Task type
            default: Default value if parsing fails
            
        Returns:
            Parsed JSON object or default
        """
        response = self.call(prompt, context, task_type)
        
        if not response.success:
            return default
        
        # Try to extract JSON from response
        content = response.content.strip()
        
        # Handle markdown code blocks
        if "```json" in content:
            start = content.find("```json") + 7
            end = content.find("```", start)
            content = content[start:end].strip()
        elif "```" in content:
            start = content.find("```") + 3
            end = content.find("```", start)
            content = content[start:end].strip()
        
        # Try to find JSON array or object
        for char, end_char in [('[', ']'), ('{', '}')]:
            if char in content:
                start = content.find(char)
                # Find matching bracket
                depth = 0
                for i, c in enumerate(content[start:], start):
                    if c == char:
                        depth += 1
                    elif c == end_char:
                        depth -= 1
                        if depth == 0:
                            content = content[start:i+1]
                            break
                break
        
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return default
    
    def stream(
        self,
        prompt: str,
        context: Optional[str] = None,
        callback: Optional[Callable[[str], None]] = None,
        include_history: bool = False,
    ):
        """
        Stream response from Claude.
        
        Args:
            prompt: User prompt
            context: BDH context
            callback: Function called with each chunk
            
        Yields:
            Response chunks
        """
        full_prompt = self._build_prompt_with_context(prompt, context)
        messages = self._build_messages(full_prompt, include_history)
        
        try:
            with self.client.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=self.BDH_SYSTEM_PROMPT,
                messages=messages
            ) as stream:
                full_response = ""
                for text in stream.text_stream:
                    full_response += text
                    if callback:
                        callback(text)
                    yield text
                
                # Update history
                self.messages.append(Message("user", prompt))
                self.messages.append(Message("assistant", full_response))
                
        except Exception as e:
            self.stats["errors"] += 1
            error_msg = f"Stream error: {str(e)}"
            if callback:
                callback(error_msg)
            yield error_msg

    async def astream(
        self,
        prompt: str,
        context: Optional[str] = None,
        callback: Optional[Callable[[str], None]] = None,
        include_history: bool = False,
    ):
        """
        Async stream response from Claude.

        Falls back to sync stream if async client is unavailable.
        """
        if not self.async_client:
            for chunk in self.stream(prompt, context=context, callback=callback, include_history=include_history):
                yield chunk
            return

        full_prompt = self._build_prompt_with_context(prompt, context)
        messages = self._build_messages(full_prompt, include_history)

        try:
            async with self.async_client.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=self.BDH_SYSTEM_PROMPT,
                messages=messages,
            ) as stream:
                full_response = ""
                async for text in stream.text_stream:
                    full_response += text
                    if callback:
                        callback(text)
                    yield text

                self.messages.append(Message("user", prompt))
                self.messages.append(Message("assistant", full_response))
        except Exception as error:
            self.stats["errors"] += 1
            error_msg = f"Stream error: {error}"
            if callback:
                callback(error_msg)
            yield error_msg
    
    def clear_history(self):
        """Clear conversation history."""
        self.messages.clear()
    
    def get_stats(self) -> dict:
        """Get usage statistics."""
        return {
            **self.stats,
            "average_latency": (
                self.stats["total_latency"] / self.stats["total_calls"]
                if self.stats["total_calls"] > 0 else 0
            ),
            "estimated_cost": self._estimate_cost()
        }
    
    def _estimate_cost(self) -> float:
        """Estimate API cost based on token usage."""
        # Approximate pricing (check Anthropic for current rates)
        input_cost_per_1k = 0.003
        output_cost_per_1k = 0.015
        
        input_cost = (self.stats["total_input_tokens"] / 1000) * input_cost_per_1k
        output_cost = (self.stats["total_output_tokens"] / 1000) * output_cost_per_1k
        
        return round(input_cost + output_cost, 4)
