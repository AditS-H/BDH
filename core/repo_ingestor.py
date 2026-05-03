"""
Repository ingestor for BDH-Claude Wrapper.

Clones or reads a repository, extracts concepts from source/doc files,
and stores them in the persistent memory graph.
"""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Set, Tuple

from .concept_extractor import ConceptExtractor
from .state_manager import StateManager


@dataclass
class IngestionResult:
    """Summary of repository ingestion."""

    source: str
    repo_path: str
    cloned: bool
    files_scanned: int = 0
    files_ingested: int = 0
    concepts_extracted: int = 0
    relations_extracted: int = 0
    skipped_files: int = 0
    errors: List[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return len(self.errors) == 0

    def summary(self) -> str:
        lines = [
            "Repository ingestion complete:",
            f"- source: {self.source}",
            f"- local path: {self.repo_path}",
            f"- cloned: {'yes' if self.cloned else 'no'}",
            f"- files scanned: {self.files_scanned}",
            f"- files ingested: {self.files_ingested}",
            f"- concepts extracted: {self.concepts_extracted}",
            f"- relations extracted: {self.relations_extracted}",
            f"- skipped files: {self.skipped_files}",
        ]
        if self.errors:
            lines.append("- errors:")
            lines.extend([f"  - {error}" for error in self.errors[:10]])
            if len(self.errors) > 10:
                lines.append(f"  - ... and {len(self.errors) - 10} more")
        return "\n".join(lines)


class RepoIngestor:
    """
    Ingest repository content into memory graph as BDH persistent state.

    This performs retrieval-oriented knowledge loading rather than model fine-tuning.
    """

    DEFAULT_EXTENSIONS = {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".swift",
        ".cs", ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
        ".php", ".rb", ".r", ".sql", ".sh", ".ps1",
        ".md", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml", ".ini",
        ".xml", ".html", ".css",
    }

    EXCLUDED_DIRS = {
        ".git", ".github", ".idea", ".vscode", "__pycache__", ".pytest_cache",
        "node_modules", "dist", "build", "target", ".venv", "venv", ".next",
    }

    def __init__(self, state_manager: StateManager, extractor: ConceptExtractor):
        self.state_manager = state_manager
        self.extractor = extractor

    def ingest(
        self,
        source: str,
        clone_root: Path,
        max_files: int = 800,
        max_file_size: int = 250_000,
        max_chars_per_file: int = 60_000,
        include_extensions: Optional[Set[str]] = None,
    ) -> IngestionResult:
        """
        Ingest repository data into memory graph.
        """
        repo_path, cloned = self._prepare_source(source, clone_root)
        result = IngestionResult(source=source, repo_path=str(repo_path), cloned=cloned)

        repo_node = f"repo:{repo_path.name}"
        self.state_manager.memory_graph.add_node(
            repo_node,
            node_type="artifact",
            metadata={"repo_name": repo_path.name, "repo_path": str(repo_path)},
        )

        exts = include_extensions or self.DEFAULT_EXTENSIONS
        for file_path in self._iter_repository_files(repo_path, max_files, exts):
            result.files_scanned += 1
            try:
                size = file_path.stat().st_size
                if size > max_file_size:
                    result.skipped_files += 1
                    continue

                text = self._read_text(file_path, max_chars=max_chars_per_file)
                if not text.strip():
                    result.skipped_files += 1
                    continue

                rel_path = file_path.relative_to(repo_path).as_posix()
                file_node = f"file:{repo_path.name}/{rel_path}"
                self.state_manager.memory_graph.add_node(
                    file_node,
                    node_type="code",
                    metadata={"path": rel_path, "repo": repo_path.name, "size": size},
                )
                self.state_manager.memory_graph.add_edge(
                    repo_node, file_node, relation_type="contains_file", weight=0.2
                )

                extraction = self.extractor.extract(text)
                path_concepts = self._extract_path_concepts(rel_path)
                concepts = [c.text for c in extraction.concepts] + path_concepts
                concepts = list(dict.fromkeys([c for c in concepts if len(c) > 1]))

                relations = [(r.source, r.target, r.relation_type) for r in extraction.relations]
                self.state_manager.memory_graph.update_from_concepts(
                    concepts=concepts,
                    relations=relations,
                    context_node=file_node,
                )

                result.files_ingested += 1
                result.concepts_extracted += len(concepts)
                result.relations_extracted += len(relations)
            except Exception as error:
                result.errors.append(f"{file_path}: {error}")

        self.state_manager.save_state()
        self.state_manager.record_interaction(
            command=f"ingest_repo {source}",
            response=result.summary(),
            verified=True,
            metadata={
                "repo_ingestion": True,
                "repo_path": str(repo_path),
                "files_ingested": result.files_ingested,
                "concepts_extracted": result.concepts_extracted,
            },
        )
        return result

    def _prepare_source(self, source: str, clone_root: Path) -> Tuple[Path, bool]:
        source = source.strip()
        if self._looks_like_git_url(source):
            clone_root.mkdir(parents=True, exist_ok=True)
            git = shutil.which("git")
            if not git:
                raise RuntimeError("git is not installed or not available in PATH")

            repo_name = self._repo_name_from_url(source)
            target_path = clone_root / repo_name
            if target_path.exists():
                suffix = 1
                while (clone_root / f"{repo_name}_{suffix}").exists():
                    suffix += 1
                target_path = clone_root / f"{repo_name}_{suffix}"

            clone = subprocess.run(
                [git, "clone", "--depth", "1", source, str(target_path)],
                capture_output=True,
                text=True,
            )
            if clone.returncode != 0:
                error_text = clone.stderr.strip() or clone.stdout.strip() or "git clone failed"
                raise RuntimeError(error_text)

            return target_path.resolve(), True

        local_path = Path(source).expanduser().resolve()
        if not local_path.exists() or not local_path.is_dir():
            raise RuntimeError(f"Source path does not exist or is not a directory: {source}")
        return local_path, False

    def _iter_repository_files(
        self,
        repo_path: Path,
        max_files: int,
        include_extensions: Set[str],
    ):
        count = 0
        for root, dirs, files in os.walk(repo_path):
            dirs[:] = [d for d in dirs if d not in self.EXCLUDED_DIRS and not d.startswith(".cache")]
            root_path = Path(root)
            for file_name in files:
                if count >= max_files:
                    return
                file_path = root_path / file_name
                if file_path.suffix.lower() not in include_extensions:
                    continue
                yield file_path
                count += 1

    def _read_text(self, file_path: Path, max_chars: int) -> str:
        raw = file_path.read_bytes()
        if b"\x00" in raw[:2048]:
            return ""
        text = raw.decode("utf-8", errors="ignore")
        return text[:max_chars]

    def _extract_path_concepts(self, rel_path: str) -> List[str]:
        parts = re.split(r"[\/_.\-]+", rel_path.lower())
        return [part for part in parts if len(part) >= 3 and not part.isdigit()]

    def _looks_like_git_url(self, source: str) -> bool:
        return bool(re.match(r"^(https?://|git@)", source)) or source.endswith(".git")

    def _repo_name_from_url(self, source: str) -> str:
        tail = source.rstrip("/").split("/")[-1]
        if tail.endswith(".git"):
            tail = tail[:-4]
        return tail or "repo"
