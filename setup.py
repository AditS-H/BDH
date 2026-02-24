"""
Setup script for BDH-Claude Wrapper.
"""

from setuptools import setup, find_packages
from pathlib import Path

# Read README
readme_path = Path(__file__).parent / "README.md"
long_description = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""

setup(
    name="claude-bdh-wrapper",
    version="1.0.0",
    author="BDH-Claude Wrapper",
    description="A stateful, hallucination-resistant AI wrapper for Claude using BDH principles",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/your-username/claude-bdh-wrapper",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
    python_requires=">=3.10",
    install_requires=[
        "anthropic>=0.39.0",
        "networkx>=3.0",
        "click>=8.0",
        "python-dotenv>=1.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "pytest-asyncio>=0.20",
            "black>=23.0",
            "mypy>=1.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "bdh=claude_bdh_wrapper.cli.main:main",
            "bdh-repl=claude_bdh_wrapper.cli.repl:interactive_repl",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
