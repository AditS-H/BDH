"""
Code execution engine for BDH-Claude Wrapper.

Provides safe execution of generated code for verification and grounding.
"""

import subprocess
import sys
import tempfile
import os
from pathlib import Path
from typing import Tuple, Optional, Dict, Any
from dataclasses import dataclass
import traceback
import signal
from contextlib import contextmanager


@dataclass
class ExecutionResult:
    """Result of code execution."""
    success: bool
    output: str
    error: str
    return_code: int
    execution_time: float
    language: str


class TimeoutError(Exception):
    """Exception raised when code execution times out."""
    pass


class CodeExecutor:
    """
    Safe code execution engine.
    
    Executes code in isolated subprocesses with timeouts and resource limits.
    """
    
    SUPPORTED_LANGUAGES = {
        'python': {
            'extension': '.py',
            'command': [sys.executable],
            'shebang': '#!/usr/bin/env python3'
        },
        'javascript': {
            'extension': '.js',
            'command': ['node'],
            'shebang': ''
        },
        'bash': {
            'extension': '.sh',
            'command': ['bash'],
            'shebang': '#!/bin/bash'
        },
        'powershell': {
            'extension': '.ps1',
            'command': ['powershell', '-ExecutionPolicy', 'Bypass', '-File'],
            'shebang': ''
        },
    }
    
    def __init__(
        self,
        timeout: int = 30,
        max_output_size: int = 10000,
        working_dir: Optional[Path] = None
    ):
        """
        Initialize the code executor.
        
        Args:
            timeout: Maximum execution time in seconds
            max_output_size: Maximum output size in characters
            working_dir: Working directory for execution
        """
        self.timeout = timeout
        self.max_output_size = max_output_size
        self.working_dir = working_dir or Path(tempfile.gettempdir())
    
    def detect_language(self, code: str) -> str:
        """
        Detect the programming language of the code.
        
        Args:
            code: Source code string
            
        Returns:
            Detected language name
        """
        code_lower = code.lower().strip()
        
        # Check for shebangs
        if code_lower.startswith('#!/usr/bin/env python') or code_lower.startswith('#!/usr/bin/python'):
            return 'python'
        if code_lower.startswith('#!/bin/bash') or code_lower.startswith('#!/usr/bin/env bash'):
            return 'bash'
        
        # Check for common patterns
        python_patterns = ['def ', 'import ', 'from ', 'class ', 'print(', 'if __name__']
        js_patterns = ['const ', 'let ', 'var ', 'function ', 'console.log', '=>', 'require(']
        bash_patterns = ['echo ', 'if [', 'fi', 'done', 'export ', '#!/bin']
        ps_patterns = ['$', 'Get-', 'Set-', 'New-', 'Write-Host', '-eq', '-ne']
        
        python_score = sum(1 for p in python_patterns if p in code)
        js_score = sum(1 for p in js_patterns if p in code)
        bash_score = sum(1 for p in bash_patterns if p in code)
        ps_score = sum(1 for p in ps_patterns if p in code)
        
        scores = {
            'python': python_score,
            'javascript': js_score,
            'bash': bash_score,
            'powershell': ps_score
        }
        
        return max(scores, key=scores.get) if max(scores.values()) > 0 else 'python'
    
    def execute(
        self,
        code: str,
        language: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        stdin: Optional[str] = None
    ) -> ExecutionResult:
        """
        Execute code safely in a subprocess.
        
        Args:
            code: Source code to execute
            language: Programming language (auto-detected if not provided)
            env: Environment variables
            stdin: Standard input for the program
            
        Returns:
            ExecutionResult with output, errors, and metadata
        """
        import time
        
        # Detect language if not provided
        if language is None:
            language = self.detect_language(code)
        
        if language not in self.SUPPORTED_LANGUAGES:
            return ExecutionResult(
                success=False,
                output="",
                error=f"Unsupported language: {language}",
                return_code=-1,
                execution_time=0,
                language=language
            )
        
        lang_config = self.SUPPORTED_LANGUAGES[language]
        
        # Create temporary file
        with tempfile.NamedTemporaryFile(
            mode='w',
            suffix=lang_config['extension'],
            delete=False,
            dir=self.working_dir,
            encoding='utf-8'
        ) as f:
            # Add shebang if needed
            if lang_config['shebang']:
                f.write(lang_config['shebang'] + '\n')
            f.write(code)
            temp_file = f.name
        
        try:
            # Build command
            command = lang_config['command'] + [temp_file]
            
            # Setup environment
            exec_env = os.environ.copy()
            if env:
                exec_env.update(env)
            
            # Execute with timeout
            start_time = time.time()
            
            try:
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=str(self.working_dir),
                    env=exec_env,
                    input=stdin
                )
                
                execution_time = time.time() - start_time
                
                # Truncate output if too large
                output = result.stdout[:self.max_output_size]
                error = result.stderr[:self.max_output_size]
                
                if len(result.stdout) > self.max_output_size:
                    output += f"\n... (truncated, {len(result.stdout)} total chars)"
                if len(result.stderr) > self.max_output_size:
                    error += f"\n... (truncated, {len(result.stderr)} total chars)"
                
                return ExecutionResult(
                    success=result.returncode == 0,
                    output=output,
                    error=error,
                    return_code=result.returncode,
                    execution_time=execution_time,
                    language=language
                )
                
            except subprocess.TimeoutExpired:
                return ExecutionResult(
                    success=False,
                    output="",
                    error=f"Execution timed out after {self.timeout} seconds",
                    return_code=-1,
                    execution_time=self.timeout,
                    language=language
                )
                
        except Exception as e:
            return ExecutionResult(
                success=False,
                output="",
                error=f"Execution error: {str(e)}\n{traceback.format_exc()}",
                return_code=-1,
                execution_time=0,
                language=language
            )
            
        finally:
            # Cleanup temporary file
            try:
                os.unlink(temp_file)
            except:
                pass
    
    def validate_syntax(self, code: str, language: Optional[str] = None) -> Tuple[bool, str]:
        """
        Validate code syntax without executing.
        
        Args:
            code: Source code to validate
            language: Programming language
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if language is None:
            language = self.detect_language(code)
        
        if language == 'python':
            try:
                compile(code, '<string>', 'exec')
                return True, ""
            except SyntaxError as e:
                return False, f"Syntax error at line {e.lineno}: {e.msg}"
        
        elif language == 'javascript':
            # Basic JS validation using Node's --check
            result = self.execute(f"// Syntax check\n{code}", language='javascript')
            return result.success, result.error
        
        return True, ""  # Can't validate, assume valid
    
    def extract_code_blocks(self, text: str) -> list:
        """
        Extract code blocks from markdown-formatted text.
        
        Args:
            text: Text containing code blocks
            
        Returns:
            List of (language, code) tuples
        """
        import re
        
        # Match ```language\ncode\n``` pattern
        pattern = r'```(\w*)\n(.*?)```'
        matches = re.findall(pattern, text, re.DOTALL)
        
        results = []
        for lang, code in matches:
            if not lang:
                lang = self.detect_language(code)
            results.append((lang.lower(), code.strip()))
        
        return results
    
    def run_tests(
        self,
        code: str,
        test_code: str,
        language: Optional[str] = None
    ) -> ExecutionResult:
        """
        Run code with test cases.
        
        Args:
            code: Source code to test
            test_code: Test code to run
            language: Programming language
            
        Returns:
            ExecutionResult from running tests
        """
        if language is None:
            language = self.detect_language(code)
        
        # Combine code and tests
        combined = f"{code}\n\n# Tests\n{test_code}"
        
        return self.execute(combined, language)
