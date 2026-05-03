"""
Code execution engine for BDH-Claude Wrapper.

Provides hardened multi-language execution for generated code.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class ExecutionResult:
    """Result of code execution."""

    success: bool
    output: str
    error: str
    return_code: int
    execution_time: float
    language: str


@dataclass
class ExecutionPolicy:
    """
    Security policy for code execution.

    The policy intentionally blocks high-risk operations by default.
    """

    max_code_size: int = 200_000
    allow_network: bool = False
    strip_sensitive_env: bool = True
    disallowed_patterns: List[str] = field(
        default_factory=lambda: [
            r"\brm\s+-rf\s+/",
            r"\bshutdown\b",
            r"\bformat\s+[a-z]:",
            r"\bmkfs\b",
            r":\(\)\s*\{\s*:\|:&\s*\};:",
            r"\bdel\s+/[a-z]*\s*[a-z]:\\",
            r"\bRemove-Item\b.+-Recurse.+-Force",
        ]
    )
    network_patterns: List[str] = field(
        default_factory=lambda: [
            r"\bcurl\b",
            r"\bwget\b",
            r"\bInvoke-WebRequest\b",
            r"\bInvoke-RestMethod\b",
            r"\brequests\.",
            r"\bhttpx\.",
            r"\burllib\.",
            r"\bsocket\b",
            r"\bfetch\s*\(",
            r"\bXMLHttpRequest\b",
        ]
    )


class CodeExecutor:
    """
    Hardened code execution engine.

    Executes code in isolated temporary directories with:
    - timeout enforcement,
    - output truncation,
    - security policy checks,
    - language runtime availability validation.
    """

    LANGUAGE_ALIASES = {
        "python": "python",
        "py": "python",
        "javascript": "javascript",
        "js": "javascript",
        "node": "javascript",
        "typescript": "typescript",
        "ts": "typescript",
        "bash": "bash",
        "sh": "bash",
        "shell": "bash",
        "powershell": "powershell",
        "pwsh": "powershell",
        "ps1": "powershell",
        "go": "go",
        "golang": "go",
        "rust": "rust",
        "rs": "rust",
        "java": "java",
        "csharp": "csharp",
        "cs": "csharp",
        "c#": "csharp",
        "c": "c",
        "cpp": "cpp",
        "c++": "cpp",
        "ruby": "ruby",
        "rb": "ruby",
        "php": "php",
        "kotlin": "kotlin",
        "kt": "kotlin",
        "swift": "swift",
        "r": "r",
        "rscript": "r",
    }

    FILE_EXTENSIONS = {
        "python": ".py",
        "javascript": ".js",
        "typescript": ".ts",
        "bash": ".sh",
        "powershell": ".ps1",
        "go": ".go",
        "rust": ".rs",
        "java": ".java",
        "csharp": ".cs",
        "c": ".c",
        "cpp": ".cpp",
        "ruby": ".rb",
        "php": ".php",
        "kotlin": ".kt",
        "swift": ".swift",
        "r": ".r",
    }

    SECURITY_SENSITIVE_ENV_MARKERS = (
        "TOKEN",
        "SECRET",
        "PASSWORD",
        "PRIVATE_KEY",
        "API_KEY",
        "ACCESS_KEY",
        "AUTH",
    )
    SECURITY_SENSITIVE_ENV_PREFIXES = (
        "ANTHROPIC_",
        "OPENAI_",
        "AZURE_",
        "AWS_",
        "GCP_",
        "GOOGLE_",
    )

    def __init__(
        self,
        timeout: int = 30,
        max_output_size: int = 10000,
        working_dir: Optional[Path] = None,
        policy: Optional[ExecutionPolicy] = None,
    ):
        self.timeout = timeout
        self.max_output_size = max_output_size
        self.working_dir = working_dir or Path(tempfile.gettempdir())
        self.policy = policy or ExecutionPolicy()

    @property
    def supported_languages(self) -> List[str]:
        """Canonical list of supported languages."""
        return sorted(self.FILE_EXTENSIONS.keys())

    def normalize_language(self, language: Optional[str]) -> Optional[str]:
        """Normalize language aliases to canonical names."""
        if not language:
            return None
        return self.LANGUAGE_ALIASES.get(language.strip().lower())

    def detect_language(self, code: str) -> str:
        """
        Detect the programming language of the code.

        Defaults to Python if no clear pattern is found.
        """
        code_lower = code.lower().strip()

        if code_lower.startswith("#!/usr/bin/env python") or code_lower.startswith("#!/usr/bin/python"):
            return "python"
        if code_lower.startswith("#!/bin/bash") or code_lower.startswith("#!/usr/bin/env bash"):
            return "bash"
        if code_lower.startswith("#!/usr/bin/env node"):
            return "javascript"

        language_patterns = {
            "python": [r"\bdef\s+\w+\(", r"\bimport\s+\w+", r"\bfrom\s+\w+\s+import\b", r"if __name__ =="],
            "javascript": [r"\bconst\s+\w+", r"\blet\s+\w+", r"\bfunction\s+\w+\(", r"console\.log", r"=>"],
            "typescript": [r"\binterface\s+\w+", r"\btype\s+\w+\s*=", r":\s*[A-Z]\w+", r"\bimplements\b"],
            "bash": [r"\becho\b", r"\bfi\b", r"\bdone\b", r"\bexport\s+\w+"],
            "powershell": [r"\bGet-\w+", r"\bSet-\w+", r"\$[A-Za-z_]\w*", r"\bWrite-Host\b"],
            "go": [r"\bpackage\s+main\b", r"\bfunc\s+\w+\(", r"\bfmt\."],
            "rust": [r"\bfn\s+\w+\(", r"\blet\s+mut\b", r"\bimpl\s+\w+"],
            "java": [r"\bpublic\s+class\b", r"\bpublic\s+static\s+void\s+main\b", r"\bSystem\.out\.println"],
            "csharp": [r"\bnamespace\s+\w+", r"\bclass\s+\w+", r"\bConsole\.WriteLine"],
            "c": [r"#include\s*<stdio\.h>", r"\bint\s+main\s*\("],
            "cpp": [r"#include\s*<iostream>", r"\bstd::", r"\bcout\s*<<"],
            "ruby": [r"\bdef\s+\w+", r"\bputs\b", r"\bend\b"],
            "php": [r"<\?php", r"\becho\b", r"\$\w+"],
            "kotlin": [r"\bfun\s+main\s*\(", r"\bval\s+\w+", r"\bprintln\s*\("],
            "swift": [r"\bimport\s+Foundation\b", r"\bfunc\s+\w+\(", r"\bprint\s*\("],
            "r": [r"\bprint\s*\(", r"<-\s*", r"\blibrary\s*\("],
        }

        scores: Dict[str, int] = {}
        for language, patterns in language_patterns.items():
            scores[language] = sum(1 for pattern in patterns if re.search(pattern, code, re.MULTILINE))

        best_language = max(scores, key=scores.get)
        return best_language if scores[best_language] > 0 else "python"

    def check_safety(self, code: str, language: Optional[str] = None) -> List[str]:
        """Return policy violations found in code."""
        violations: List[str] = []
        normalized_language = self.normalize_language(language) if language else self.detect_language(code)
        _ = normalized_language  # Explicitly reserved for future language-specific policy branching.

        if len(code) > self.policy.max_code_size:
            violations.append(
                f"Code exceeds max size ({len(code)} > {self.policy.max_code_size} characters)"
            )

        for pattern in self.policy.disallowed_patterns:
            if re.search(pattern, code, re.IGNORECASE | re.MULTILINE):
                violations.append(f"Disallowed operation detected: /{pattern}/")

        if not self.policy.allow_network:
            for pattern in self.policy.network_patterns:
                if re.search(pattern, code, re.IGNORECASE | re.MULTILINE):
                    violations.append(f"Network operation blocked by policy: /{pattern}/")

        return violations

    def execute(
        self,
        code: str,
        language: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        stdin: Optional[str] = None,
    ) -> ExecutionResult:
        """
        Execute code with policy enforcement and runtime/tool checks.
        """
        start_time = time.time()
        normalized_language = self.normalize_language(language) if language else None
        if not normalized_language:
            normalized_language = self.detect_language(code)

        if normalized_language not in self.FILE_EXTENSIONS:
            return ExecutionResult(
                success=False,
                output="",
                error=f"Unsupported language: {language or normalized_language}",
                return_code=-1,
                execution_time=0.0,
                language=language or normalized_language,
            )

        safety_violations = self.check_safety(code, normalized_language)
        if safety_violations:
            return ExecutionResult(
                success=False,
                output="",
                error="Execution blocked by safety policy:\n- " + "\n- ".join(safety_violations),
                return_code=-1,
                execution_time=0.0,
                language=normalized_language,
            )

        self.working_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bdh_exec_", dir=str(self.working_dir)) as temp_dir:
            temp_path = Path(temp_dir)
            source_file = self._create_source_file(temp_path, code, normalized_language)

            try:
                commands = self._build_commands(normalized_language, source_file, temp_path)
            except RuntimeError as error:
                return ExecutionResult(
                    success=False,
                    output="",
                    error=str(error),
                    return_code=-1,
                    execution_time=time.time() - start_time,
                    language=normalized_language,
                )

            prepared_env = self._build_execution_env(env)

            stage_stdout = ""
            stage_stderr = ""
            stage_return_code = 0

            for stage_index, command in enumerate(commands):
                is_last_stage = stage_index == len(commands) - 1
                try:
                    completed = subprocess.run(
                        command,
                        capture_output=True,
                        text=True,
                        timeout=self.timeout,
                        cwd=str(temp_path),
                        env=prepared_env,
                        input=stdin if is_last_stage else None,
                    )
                except subprocess.TimeoutExpired:
                    return ExecutionResult(
                        success=False,
                        output="",
                        error=f"Execution timed out after {self.timeout} seconds",
                        return_code=-1,
                        execution_time=time.time() - start_time,
                        language=normalized_language,
                    )
                except OSError as error:
                    return ExecutionResult(
                        success=False,
                        output="",
                        error=f"Execution failed to start: {error}",
                        return_code=-1,
                        execution_time=time.time() - start_time,
                        language=normalized_language,
                    )

                stage_stdout = completed.stdout or ""
                stage_stderr = completed.stderr or ""
                stage_return_code = completed.returncode

                if completed.returncode != 0:
                    command_display = " ".join(command)
                    return ExecutionResult(
                        success=False,
                        output=self._truncate_output(stage_stdout),
                        error=f"Command failed ({command_display}):\n{self._truncate_output(stage_stderr)}",
                        return_code=stage_return_code,
                        execution_time=time.time() - start_time,
                        language=normalized_language,
                    )

            return ExecutionResult(
                success=True,
                output=self._truncate_output(stage_stdout),
                error=self._truncate_output(stage_stderr),
                return_code=stage_return_code,
                execution_time=time.time() - start_time,
                language=normalized_language,
            )

    def validate_syntax(self, code: str, language: Optional[str] = None) -> Tuple[bool, str]:
        """Validate syntax for supported languages without running the final program."""
        normalized_language = self.normalize_language(language) if language else None
        if not normalized_language:
            normalized_language = self.detect_language(code)

        if normalized_language not in self.FILE_EXTENSIONS:
            return False, f"Unsupported language: {language or normalized_language}"

        safety_violations = self.check_safety(code, normalized_language)
        if safety_violations:
            return False, "Blocked by safety policy: " + "; ".join(safety_violations)

        if normalized_language == "python":
            try:
                compile(code, "<string>", "exec")
                return True, ""
            except SyntaxError as error:
                return False, f"Line {error.lineno}: {error.msg}"

        self.working_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bdh_syntax_", dir=str(self.working_dir)) as temp_dir:
            temp_path = Path(temp_dir)
            source_file = self._create_source_file(temp_path, code, normalized_language)

            try:
                command = self._build_syntax_command(normalized_language, source_file, temp_path)
            except RuntimeError as error:
                return False, str(error)

            if not command:
                return True, ""

            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=str(temp_path),
                    env=self._build_execution_env(None),
                )
            except subprocess.TimeoutExpired:
                return False, f"Syntax validation timed out after {self.timeout} seconds"
            except OSError as error:
                return False, f"Syntax validation failed to start: {error}"

            if completed.returncode == 0:
                return True, ""

            error_text = (completed.stderr or completed.stdout or "Syntax validation failed").strip()
            return False, self._truncate_output(error_text)

    def extract_code_blocks(self, text: str) -> List[Tuple[str, str]]:
        """Extract markdown code blocks as (language, code)."""
        pattern = r"```([\w#+.\-]*)\n(.*?)```"
        matches = re.findall(pattern, text, re.DOTALL)

        blocks: List[Tuple[str, str]] = []
        for raw_language, code in matches:
            language = self.normalize_language(raw_language) if raw_language else None
            if not language:
                language = self.detect_language(code)
            blocks.append((language, code.strip()))
        return blocks

    def run_tests(self, code: str, test_code: str, language: Optional[str] = None) -> ExecutionResult:
        """Run code plus test code in a single execution unit."""
        normalized_language = self.normalize_language(language) if language else self.detect_language(code)
        comment_prefix = self._comment_prefix_for_language(normalized_language)
        combined = f"{code}\n\n{comment_prefix} Tests\n{test_code}"
        return self.execute(combined, normalized_language)

    def _create_source_file(self, temp_path: Path, code: str, language: str) -> Path:
        extension = self.FILE_EXTENSIONS[language]

        if language == "java":
            class_name = self._detect_java_main_class_name(code)
            file_name = f"{class_name}.java" if class_name else f"Main{extension}"
        else:
            file_name = f"main{extension}"

        source_file = temp_path / file_name
        source_file.write_text(code, encoding="utf-8")
        return source_file

    def _build_commands(self, language: str, source_file: Path, temp_path: Path) -> List[List[str]]:
        if language == "python":
            python = self._require_tool([sys.executable], "python runtime")
            return [[python, "-I", "-B", str(source_file)]]

        if language == "javascript":
            node = self._require_tool(["node"], "node runtime")
            return [[node, str(source_file)]]

        if language == "typescript":
            tsx = self._find_tool(["tsx"])
            if tsx:
                return [[tsx, str(source_file)]]
            ts_node = self._find_tool(["ts-node"])
            if ts_node:
                return [[ts_node, str(source_file)]]
            deno = self._find_tool(["deno"])
            if deno:
                return [[deno, "run", "--quiet", str(source_file)]]
            raise RuntimeError("Missing TypeScript runtime. Install one of: tsx, ts-node, or deno.")

        if language == "bash":
            bash = self._require_tool(["bash"], "bash runtime")
            return [[bash, str(source_file)]]

        if language == "powershell":
            ps = self._find_tool(["pwsh", "powershell"])
            if not ps:
                raise RuntimeError("Missing PowerShell runtime. Install pwsh or powershell.")
            return [[ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(source_file)]]

        if language == "go":
            go = self._require_tool(["go"], "go toolchain")
            return [[go, "run", str(source_file)]]

        if language == "rust":
            rustc = self._require_tool(["rustc"], "rust compiler")
            binary = temp_path / self._binary_name("program")
            return [[rustc, str(source_file), "-o", str(binary)], [str(binary)]]

        if language == "java":
            javac = self._require_tool(["javac"], "java compiler")
            java = self._require_tool(["java"], "java runtime")
            class_name = source_file.stem
            return [[javac, str(source_file)], [java, "-cp", str(temp_path), class_name]]

        if language == "csharp":
            csc = self._find_tool(["csc"])
            if csc:
                binary = temp_path / self._binary_name("program")
                return [[csc, "/nologo", f"/out:{binary}", str(source_file)], [str(binary)]]
            raise RuntimeError("Missing C# compiler. Install csc (from .NET SDK/Build Tools).")

        if language == "c":
            compiler = self._find_tool(["gcc", "clang"])
            if not compiler:
                raise RuntimeError("Missing C compiler. Install gcc or clang.")
            binary = temp_path / self._binary_name("program")
            return [[compiler, str(source_file), "-o", str(binary)], [str(binary)]]

        if language == "cpp":
            compiler = self._find_tool(["g++", "clang++"])
            if not compiler:
                raise RuntimeError("Missing C++ compiler. Install g++ or clang++.")
            binary = temp_path / self._binary_name("program")
            return [[compiler, str(source_file), "-o", str(binary)], [str(binary)]]

        if language == "ruby":
            ruby = self._require_tool(["ruby"], "ruby runtime")
            return [[ruby, str(source_file)]]

        if language == "php":
            php = self._require_tool(["php"], "php runtime")
            return [[php, str(source_file)]]

        if language == "kotlin":
            kotlinc = self._require_tool(["kotlinc"], "kotlin compiler")
            java = self._require_tool(["java"], "java runtime")
            jar_path = temp_path / "program.jar"
            return [[kotlinc, str(source_file), "-include-runtime", "-d", str(jar_path)], [java, "-jar", str(jar_path)]]

        if language == "swift":
            swift = self._require_tool(["swift"], "swift runtime")
            return [[swift, str(source_file)]]

        if language == "r":
            rscript = self._require_tool(["Rscript"], "R runtime")
            return [[rscript, str(source_file)]]

        raise RuntimeError(f"Unsupported language: {language}")

    def _build_syntax_command(
        self, language: str, source_file: Path, temp_path: Path
    ) -> Optional[List[str]]:
        if language == "javascript":
            node = self._require_tool(["node"], "node runtime")
            return [node, "--check", str(source_file)]

        if language == "typescript":
            tsc = self._find_tool(["tsc"])
            if not tsc:
                raise RuntimeError("Missing TypeScript compiler (tsc) for syntax validation.")
            return [tsc, "--noEmit", "--pretty", "false", str(source_file)]

        if language == "bash":
            bash = self._require_tool(["bash"], "bash runtime")
            return [bash, "-n", str(source_file)]

        if language == "ruby":
            ruby = self._require_tool(["ruby"], "ruby runtime")
            return [ruby, "-c", str(source_file)]

        if language == "php":
            php = self._require_tool(["php"], "php runtime")
            return [php, "-l", str(source_file)]

        if language == "go":
            go = self._require_tool(["go"], "go toolchain")
            return [go, "fmt", str(source_file)]

        if language == "rust":
            rustc = self._require_tool(["rustc"], "rust compiler")
            return [rustc, "--emit=metadata", str(source_file), "-o", str(temp_path / "program.rmeta")]

        if language == "java":
            javac = self._require_tool(["javac"], "java compiler")
            return [javac, str(source_file)]

        if language == "csharp":
            csc = self._find_tool(["csc"])
            if not csc:
                raise RuntimeError("Missing C# compiler (csc) for syntax validation.")
            return [csc, "/nologo", "/target:library", str(source_file)]

        if language == "c":
            compiler = self._find_tool(["gcc", "clang"])
            if not compiler:
                raise RuntimeError("Missing C compiler for syntax validation.")
            return [compiler, "-fsyntax-only", str(source_file)]

        if language == "cpp":
            compiler = self._find_tool(["g++", "clang++"])
            if not compiler:
                raise RuntimeError("Missing C++ compiler for syntax validation.")
            return [compiler, "-fsyntax-only", str(source_file)]

        if language == "kotlin":
            kotlinc = self._require_tool(["kotlinc"], "kotlin compiler")
            return [kotlinc, str(source_file), "-d", str(temp_path / "syntax.jar")]

        if language == "swift":
            swiftc = self._find_tool(["swiftc"])
            if swiftc:
                return [swiftc, "-parse", str(source_file)]
            swift = self._find_tool(["swift"])
            if swift:
                return [swift, str(source_file), "-typecheck"]
            raise RuntimeError("Missing Swift compiler/runtime for syntax validation.")

        if language == "r":
            rscript = self._require_tool(["Rscript"], "R runtime")
            script_path = str(source_file).replace("\\", "\\\\")
            return [rscript, "--vanilla", "-e", f"parse(file='{script_path}')"]

        return None

    def _build_execution_env(self, env: Optional[Dict[str, str]]) -> Dict[str, str]:
        prepared_env = os.environ.copy()
        if env:
            prepared_env.update(env)

        if self.policy.strip_sensitive_env:
            for key in list(prepared_env.keys()):
                upper = key.upper()
                if any(marker in upper for marker in self.SECURITY_SENSITIVE_ENV_MARKERS):
                    prepared_env.pop(key, None)
                    continue
                if any(upper.startswith(prefix) for prefix in self.SECURITY_SENSITIVE_ENV_PREFIXES):
                    prepared_env.pop(key, None)

        return prepared_env

    def _truncate_output(self, text: str) -> str:
        if len(text) <= self.max_output_size:
            return text
        return f"{text[:self.max_output_size]}\n... (truncated, {len(text)} total chars)"

    def _binary_name(self, base_name: str) -> str:
        return f"{base_name}.exe" if os.name == "nt" else base_name

    def _detect_java_main_class_name(self, code: str) -> Optional[str]:
        match = re.search(r"public\s+class\s+([A-Za-z_]\w*)", code)
        return match.group(1) if match else None

    def _comment_prefix_for_language(self, language: str) -> str:
        if language in {"python", "bash", "ruby", "r"}:
            return "#"
        if language in {"javascript", "typescript", "go", "rust", "java", "csharp", "c", "cpp", "kotlin", "swift", "php"}:
            return "//"
        if language == "powershell":
            return "#"
        return "#"

    def _find_tool(self, candidates: List[str]) -> Optional[str]:
        for candidate in candidates:
            if not candidate:
                continue
            if os.path.isabs(candidate) and os.path.exists(candidate):
                return candidate
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def _require_tool(self, candidates: List[str], tool_purpose: str) -> str:
        tool = self._find_tool(candidates)
        if tool:
            return tool
        raise RuntimeError(f"Missing required tool for {tool_purpose}: tried {', '.join(candidates)}")
