# BDH Wrapper: How It Was Hardened, How It Is Validated, and Why It Outperforms Stateless LLM Usage

## 1. Scope and intent

This document explains three things in detail:

1. **How the backend was hardened and upgraded**
2. **How correctness and safety are validated**
3. **Why this architecture is stronger than a normal stateless LLM chat workflow (including default “prompt-response only” usage)**

The focus is on the actual implementation in this repository, not generic theory.

---

## 2. What was implemented (with exact code locations)

## 2.1 Hardened multi-language execution engine

**File:** `utils/code_executor.py`

### What was added

- `ExecutionPolicy` with explicit security controls:
  - `max_code_size`
  - `allow_network` (default `False`)
  - `strip_sensitive_env` (default `True`)
  - `disallowed_patterns` for destructive operations
  - `network_patterns` for outbound/network behavior

- `CodeExecutor` improvements:
  - Language normalization (`normalize_language`)
  - Language detection (`detect_language`)
  - Policy enforcement (`check_safety`)
  - Syntax-only validation (`validate_syntax`)
  - Isolated execution in temp directories (`TemporaryDirectory`)
  - Runtime/toolchain detection with explicit missing-tool errors
  - Output truncation and timeout handling
  - Sensitive env variable stripping before execution

### Supported execution languages

- Python
- JavaScript
- TypeScript
- Bash
- PowerShell
- Go
- Rust
- Java
- C#
- C
- C++
- Ruby
- PHP
- Kotlin
- Swift
- R

This is implemented through canonical language mappings in `LANGUAGE_ALIASES`, extension mapping in `FILE_EXTENSIONS`, and language-specific command assembly in `_build_commands`.

### Why this matters

This changes execution from “best effort run” to **policy-gated, tool-checked, isolated execution** with predictable failure modes.

---

## 2.2 Verifier upgraded from surface checks to code-aware validation

**File:** `core/verifier.py`

### What was added

- Verifier now accepts a `CodeExecutor` instance (`code_executor` in `__init__`).
- In `_check_code`, each extracted code block is:
  1. Language-normalized
  2. Passed through `check_safety(...)`
  3. Passed through `validate_syntax(...)`
- High-severity issues are generated for:
  - Unsafe patterns (`category="security"`)
  - Syntax/validation errors (`category="code_error"`)
- Duplicate findings are collapsed via `_deduplicate_issues`.

### Verification stack now includes

1. Hallucination pattern checks
2. Language-specific style/error checks
3. **Security policy checks on code blocks**
4. **Syntax validation per language/toolchain**
5. Uncertainty marker detection
6. Context consistency checks
7. Optional Claude-assisted deeper verification pass

### Why this matters

Verification now checks **whether code is safe and structurally valid**, not just whether output “looks plausible.”

---

## 2.3 Async streaming pipeline added without breaking sync compatibility

**File:** `core/claude_client.py`

### What was added

- `AsyncAnthropic` client initialization (`self.async_client`)
- `acall(...)` for async request/response
- `astream(...)` for async token streaming
- Sync fallback behavior if async client is unavailable

### Backward compatibility

- Existing sync methods (`call`, `stream`) remain available.
- Async paths are additive and called only where enabled.

### Why this matters

The system can stream in a modern non-blocking path while preserving the previous sync behavior as a fallback.

---

## 2.4 Backend integration in runtime paths

### CLI engine integration

**File:** `cli/main.py`

- Creates a hardened `CodeExecutor` using config:
  - `execution_timeout`
  - `execution_allow_network`
- Passes executor into `Verifier`.
- Adds `_collect_async_stream(...)` and `_collect_stream(...)`.
- Uses async stream path when `config.async_streaming` is enabled.

### Classic REPL integration

**File:** `cli/repl.py`

- Uses hardened `CodeExecutor` + `ExecutionPolicy`
- Injects same executor into verifier
- Uses async streaming path when configured

### Enhanced chat UI integration

**File:** `cli/chat_ui.py`

- Rewired to use actual `ClaudeClient.call/stream/astream` methods
- Added context retrieval before generation
- Added concept extraction + graph update flow
- Added interaction persistence through `record_interaction(...)`
- Added verification warning display when checks fail

### Why this matters

Hardening is not only in utility classes; it is wired into **actual user-facing execution paths**.

---

## 2.5 Config surface exposed for operational control

**Files:** `utils/config.py`, `.env.example`, `README.md`

New runtime controls:

- `BDH_ASYNC_STREAMING=true|false`
- `BDH_EXEC_TIMEOUT=<seconds>`
- `BDH_EXEC_ALLOW_NETWORK=true|false`

And validation in config:

- `execution_timeout` must be positive.

---

## 3. End-to-end processing flow (current)

For a typical command in CLI/REPL:

1. Load context from `StateManager.get_context_summary(...)`
2. Optional task decomposition for complex tasks
3. Generate model output (sync or async streaming path)
4. Run verifier:
   - pattern checks
   - code checks
   - safety checks
   - syntax checks
5. Extract concepts and relations from output
6. Update memory graph (`update_from_concepts(...)`)
7. Persist interaction in SQLite (`record_interaction(...)`)

This creates a closed loop: **generate → verify → learn → persist**.

---

## 4. Validation methodology

## 4.1 Validation layers in the product

### Layer A: Static/policy validation

- Every code block can be checked with:
  - `check_safety(...)`
  - `validate_syntax(...)`
- Fails early for disallowed operations, blocked network access, oversized payloads, or syntax errors.

### Layer B: Runtime validation

- If execution is requested, `execute(...)` runs with:
  - timeout
  - isolated working directory
  - constrained environment variables
  - deterministic command chain per language

### Layer C: Semantic verification

- Verifier adds hallucination, uncertainty, and consistency checks.
- Optional Claude secondary verifier adds deeper semantic review.

### Layer D: Persistent traceability

- Interaction history, session metadata, and graph state are stored in SQLite.
- This enables post-hoc inspection and reproducibility of outcomes.

---

## 4.2 Operational validation runbook

From repository root:

```bash
python -m pytest -q
python -m compileall -q .
```

Interpretation:

- `pytest`: unit/integration test health (if tests exist).
- `compileall`: syntax sanity across Python modules.

### Current environment note

In this specific automation environment, shell-driven command validation was blocked by missing `pwsh.exe`.  
That is an environment tooling issue, not an application logic change.

---

## 4.3 Functional acceptance checks (recommended)

1. **Safety gate check**
   - Prompt model to output dangerous script (`rm -rf` style)
   - Confirm execution is blocked with policy violation message

2. **Syntax gate check**
   - Prompt model for intentionally malformed code
   - Confirm verifier flags syntax issue before trusting output

3. **Toolchain check**
   - Request execution in a language whose runtime is missing
   - Confirm explicit “missing tool/runtime” error is returned

4. **Async stream check**
   - Enable `BDH_ASYNC_STREAMING=true`
   - Confirm streaming still functions and history is persisted

5. **Persistence check**
   - Run multiple interactions
   - Confirm context continuity and growth of graph/session history

---

## 5. Why this is stronger than normal stateless LLM usage

This section compares architecture, not model IQ.

| Dimension | Typical stateless LLM chat flow | This BDH wrapper |
|---|---|---|
| Memory continuity | Limited to current chat context | Persistent graph + SQLite sessions |
| Output trust model | User manually decides trust | Structured verifier with safety/syntax checks |
| Code execution safety | Often ad hoc/manual | Policy-gated, isolated, timeout-bound execution |
| Language execution coverage | Usually one or few manually handled languages | Broad multi-language command orchestration |
| Streaming resilience | Depends on client implementation | Async + sync fallback paths |
| Task complexity handling | One-shot prompts | Task decomposition + subtask progression |
| Auditability | Often weak/no durable logs | Interaction + state persistence for traceability |

## 5.1 Concrete practical advantages

1. **Lower silent-failure risk**
   - Unsafe or invalid code is surfaced as explicit issues.

2. **Higher repeatability**
   - Session and graph persistence reduces “forget and re-explain” loops.

3. **Safer execution by default**
   - Destructive/network-sensitive patterns are blocked unless explicitly allowed.

4. **Better operator control**
   - Behavior can be tuned via config/env flags without code changes.

5. **Improved UX under load**
   - Async streaming path supports responsive token streaming with fallback behavior.

---

## 6. Important caveats (honest boundaries)

1. This is **not** a formal sandbox like a hardened container/VM boundary yet.
2. Real execution coverage depends on installed local runtimes/toolchains.
3. Heuristic detectors (hallucination/safety patterns) reduce risk but are not perfect.
4. This architecture improves reliability and control; it does not make any LLM infallible.

---

## 7. Summary

The project now implements a **defensive, stateful, and verifiable orchestration layer** around LLM outputs:

- hardened multi-language execution,
- explicit safety and syntax gates,
- async streaming with graceful fallback,
- persistent memory and traceability.

Compared to default stateless LLM usage, this system is materially stronger for engineering workflows where correctness, safety, and continuity matter.
