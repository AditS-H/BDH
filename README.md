# 🐉 BDH-Claude Wrapper

**A Stateful, Hallucination-Resistant AI System Built on Claude**

This project implements [Baby Dragon Hatchling (BDH)](https://github.com/pathwaycom/bdh) principles as an external wrapper around Anthropic's Claude API. It provides persistent memory, task decomposition, output verification, and Hebbian-inspired learning—all without modifying Claude's internals.

## ✨ Features

- **🧠 Persistent Memory Graph**: NetworkX-based knowledge graph that remembers concepts and relationships across sessions
- **🔗 Hebbian Learning**: Connections strengthen based on co-activation patterns ("neurons that fire together wire together")
- **✂️ Task Decomposition**: Automatically breaks complex commands into manageable subtasks
- **✅ Output Verification**: Checks responses for hallucinations, code errors, and inconsistencies
- **🎯 Query-Aware Retrieval**: RAG-like context selection using lexical match + graph relevance + related-node expansion
- **💾 State Persistence**: SQLite-based storage for sessions, interactions, and graph snapshots
- **🖥️ Interactive REPL**: Rich command-line interface with streaming output
- **⚡ Hardened Multi-Language Code Execution**: Policy-guarded execution in isolated temp workspaces with runtime/tool checks
- **🌊 Async Streaming Support**: Async streaming path for smoother real-time output handling

## 🚀 Quick Start

### Installation

```bash
# Clone/navigate to the project
cd claude_bdh_wrapper

# Install dependencies
pip install -r requirements.txt

# Or install as a package
pip install -e .
```

### Configuration

1. Copy the environment template:
```bash
cp .env.example .env
```

2. Add your Anthropic API key to `.env`:
```
ANTHROPIC_API_KEY=your_key_here
```

### Usage

#### Interactive REPL (Recommended)
```bash
python bdh.py repl
```

#### Single Command
```bash
python bdh.py run "explain how neural networks work"
```

#### With Streaming
```bash
python bdh.py run -s "write a Python function to sort a list"
```

#### Execute Generated Code
```bash
python bdh.py run -x "write a hello world program in Python"
```

#### Ingest a Repository into Memory (RAG Training)
```bash
python bdh.py ingest-repo https://github.com/owner/repo
```

```bash
python bdh.py ingest-repo E:\path\to\local\repo
```

## 📁 Project Structure

```
claude_bdh_wrapper/
├── __init__.py           # Package initialization
├── bdh.py               # Main entry point
├── requirements.txt     # Dependencies
├── setup.py            # Package setup
├── .env.example        # Environment template
│
├── core/               # Core modules
│   ├── memory_graph.py     # NetworkX-based memory graph with Hebbian updates
│   ├── state_manager.py    # SQLite persistence and session management
│   ├── claude_client.py    # Anthropic API wrapper with BDH prompting
│   ├── task_decomposer.py  # Task breakdown and dependency tracking
│   ├── verifier.py         # Hallucination and error detection
│   ├── concept_extractor.py # NLP-based concept and relation extraction
│   └── repo_ingestor.py    # Repository ingestion into memory graph
│
├── utils/              # Utilities
│   ├── config.py          # Configuration management
│   ├── logger.py          # Logging with metrics
│   └── code_executor.py   # Safe code execution
│
└── cli/                # Command-line interface
    ├── main.py            # CLI commands
    └── repl.py            # Interactive REPL
```

## 🎯 Core Concepts

### Memory Graph

The memory graph stores concepts as nodes and relationships as edges:

```python
from claude_bdh_wrapper.core.memory_graph import MemoryGraph

graph = MemoryGraph(learning_rate=0.05)
graph.add_node("Python", node_type="language")
graph.add_node("Flask", node_type="framework")
graph.add_edge("Flask", "Python", relation_type="depends_on")

# Get summary for prompts
print(graph.get_summary())
```

### Hebbian Updates

Connections strengthen when concepts co-occur:

```python
# When "Flask" and "API" appear together, their connection strengthens
graph.update_from_concepts(
    concepts=["Flask", "API", "REST"],
    relations=[("Flask", "API", "implements")]
)
```

### Task Decomposition

Complex tasks are broken into subtasks:

```python
from claude_bdh_wrapper.core.task_decomposer import TaskDecomposer

decomposer = TaskDecomposer(claude_client=client)
result = decomposer.decompose("make me an OS")

for task in result.subtasks:
    print(f"{task.id}. {task.title}")
```

### Output Verification

Check responses for issues:

```python
from claude_bdh_wrapper.core.verifier import Verifier

verifier = Verifier(claude_client=client)
result = verifier.verify(response, original_command=command)

if not result.passed:
    for issue in result.issues:
        print(f"[{issue.severity}] {issue.description}")
```

## 🖥️ REPL Commands

| Command | Description |
|---------|-------------|
| `/help` | Show help message |
| `/quit` | Exit the REPL |
| `/clear` | Clear conversation history |
| `/graph` | Show memory graph |
| `/stats` | Show session statistics |
| `/save` | Save current state |
| `/history` | Show command history |
| `/exec` | Execute code in last response |
| `/verify` | Verify last response |
| `/context` | Show current context |
| `/sessions` | List all sessions |
| `/new` | Start a new session |
| `/stream` | Toggle streaming mode |
| `/verbose` | Toggle verbose mode |

## ⚙️ Configuration Options

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Your Anthropic API key | Required |
| `BDH_MODEL_NAME` | Claude model to use | `claude-sonnet-4-20250514` |
| `BDH_MAX_TOKENS` | Max tokens per response | `4096` |
| `BDH_TEMPERATURE` | Sampling temperature | `0.7` |
| `BDH_LEARNING_RATE` | Hebbian learning rate | `0.05` |
| `BDH_DECAY_RATE` | Edge decay rate | `0.01` |
| `BDH_DB_FILE` | State database filename | `bdh_state.db` |
| `BDH_VERIFY_OUTPUTS` | Enable verification | `true` |
| `BDH_ASYNC_STREAMING` | Enable async streaming path | `true` |
| `BDH_EXEC_TIMEOUT` | Code execution timeout (seconds) | `30` |
| `BDH_EXEC_ALLOW_NETWORK` | Allow network calls in code execution | `false` |
| `BDH_VERBOSE` | Verbose logging | `false` |
| `BDH_DEBUG` | Debug mode | `false` |

## 💻 Supported Execution Languages

Code execution now supports these primary language runtimes (when installed on your machine):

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

### Programmatic Configuration

```python
from claude_bdh_wrapper.utils.config import Config

config = Config()
config.model.temperature = 0.5
config.hebbian.learning_rate = 0.1
config.verify_outputs = True
```

## 📊 How It Works

### The BDH Pipeline

1. **Input Processing**: User command received
2. **Context Retrieval**: Memory graph summary injected into prompt
3. **Task Decomposition**: Complex tasks split into subtasks
4. **Claude Processing**: Send to Claude API with BDH-aware system prompt
5. **Output Verification**: Check for hallucinations and errors
6. **Concept Extraction**: Extract entities and relationships from response
7. **Graph Update**: Apply Hebbian learning to strengthen connections
8. **State Persistence**: Save updated graph to SQLite

### Hebbian Learning Mathematics

For nodes A and B co-activated:
```
weight(A→B) += η × activation(A) × activation(B)
```
Where η is the learning rate (default: 0.05).

### Scale-Free Graph Emergence

Through natural usage, the graph develops a power-law degree distribution—highly connected "hub" concepts emerge organically, similar to brain networks.

## 🧪 Example Session

```
❯ make me a simple REST API in Python

🔄 Task decomposed into 5 subtasks:
  1. Define API requirements
  2. Setup project structure
  3. Install dependencies
  4. Implement endpoints
  5. Add error handling

📌 [1/5] Define API requirements
─────────────────────────

For a simple REST API, we'll need:
- Framework: Flask or FastAPI
- Endpoints: CRUD operations
- Data: In-memory store (for simplicity)
...

✅ Completed 5/5 subtasks
```

## 🔮 Limitations & Future Work

- **Not Native BDH**: This is an external simulation, not true neural architecture
- **API Dependency**: Requires Anthropic API access
- **Verification Accuracy**: ~50% hallucination reduction (not perfect)
- **Context Window**: Still limited by Claude's context (though mitigated by memory graph)

### Planned Improvements

- [ ] Container-level sandboxing (Docker/VM isolation)
- [ ] Multi-model support (OpenAI, local models)
- [ ] Graph visualization UI
- [ ] Plugin system for custom extractors

## 📄 License

MIT License - See LICENSE file for details.

## 🙏 Credits

- Inspired by [Baby Dragon Hatchling](https://github.com/pathwaycom/bdh) by Pathway AI
- Built on [Anthropic's Claude](https://www.anthropic.com/)
- Memory graph powered by [NetworkX](https://networkx.org/)

---

*"Neurons that fire together, wire together"* — Donald Hebb
