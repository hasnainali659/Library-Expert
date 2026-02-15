# Library Expert

Local documentation agent for the LangChain ecosystem (LangChain, LangGraph, Deep Agents) with auto-updates, version tracking, deprecation awareness, and Cursor MCP integration.

## Features

- **Multi-repo indexing**: Clones and indexes both docs and source code for LangChain, LangGraph, and Deep Agents
- **Dual retrieval**: Vector search (semantic) + keyword index (exact) running in parallel
- **Deprecation tracking**: Scans `@deprecated` decorators in source code, warns before suggesting deprecated APIs
- **Version awareness**: Detects your installed package versions, tags docs accordingly
- **Cross-reference expansion**: Automatically loads related topics when you query
- **Query classification**: Routes queries to the right doc types (guide, API ref, examples, migration)
- **Compiled output**: Complete markdown files for offline use or direct LLM feeding
- **Cursor MCP server**: 9 tools exposed directly in Cursor IDE across all your repos
- **CLI**: Full-featured command-line interface

## Requirements

- Python >= 3.11
- Git

## Installation (one time)

```bash
cd C:\Repos\Library_Expert
pip install -e .
```

## First-Time Setup (one time)

Clones all 4 repos, processes docs + source code, builds all indexes, compiles output files, detects installed versions.

```bash
cd C:\Repos\Library_Expert
library-expert init
```

This takes ~5 minutes. After this, the MCP server is ready and works globally in Cursor.

## Manual Commands Reference

All commands must be run from the Library Expert directory:

```bash
cd C:\Repos\Library_Expert
```

### Update Documentation

Pull latest changes from all repos and re-index only what changed:

```bash
library-expert update
```

Update only a specific library:

```bash
library-expert update langchain
library-expert update langgraph
library-expert update deepagents
```

### Check Index Status

See what's indexed, how many chunks/examples/deprecations, and when it was last updated:

```bash
library-expert status
```

### Search Documentation

Search across all libraries:

```bash
library-expert query "How to use streaming with ChatAnthropic"
```

Search within a specific library:

```bash
library-expert query "StateGraph persistence" --lib langgraph
library-expert query "create_deep_agent tools" --lib deepagents
library-expert query "Django ForeignKey many-to-one" --lib django
library-expert query "useState hook examples" --lib react
library-expert query "modal.Image GPU containers" --lib modal
library-expert query "LoRA fine-tuning hyperparameters" --lib unsloth
```

### Check Deprecations

List all deprecated symbols across the ecosystem:

```bash
library-expert check-deprecations
```

Check a specific symbol:

```bash
library-expert check-deprecations ConversationChain
library-expert check-deprecations LLMChain
```

### View Changelog

See what changed between versions:

```bash
library-expert changelog langchain 0.3 1.0
library-expert changelog langgraph 0.4 1.0
library-expert changelog deepagents 0.3 0.4
```

### Recompile Output Files

Regenerate the compiled markdown files in `output/`:

```bash
library-expert compile
```

Compile only a specific library:

```bash
library-expert compile --lib langchain
library-expert compile --lib langgraph
```

Regenerate the combined ecosystem file (all libraries in one):

```bash
library-expert compile --ecosystem
```

### Start MCP Server Manually

If you need to test the MCP server outside Cursor:

```bash
library-expert serve
```

## Output Files

After init or compile, these files are generated in `output/`:

| File | Description |
|------|-------------|
| `langchain/langchain_complete.md` | Full LangChain docs (guides + API ref + examples + deprecations) |
| `langchain/langchain_api_reference.md` | API reference only (signatures, type hints, docstrings) |
| `langchain/langchain_examples.md` | All official code examples |
| `langgraph/langgraph_complete.md` | Full LangGraph docs |
| `langgraph/langgraph_api_reference.md` | LangGraph API reference |
| `langgraph/langgraph_examples.md` | LangGraph code examples |
| `deepagents/deepagents_complete.md` | Full Deep Agents docs |
| `deepagents/deepagents_examples.md` | Deep Agents code examples |
| `django/django_complete.md` | Full Django docs (topics + ref + howto) |
| `django/django_api_reference.md` | Django API reference |
| `django/django_examples.md` | Django code examples |
| `react/react_complete.md` | Full React docs (learn + reference) |
| `react/react_examples.md` | React code examples |
| `modal/modal_complete.md` | Full Modal docs (guide + examples + reference) |
| `modal/modal_api_reference.md` | Modal API reference |
| `modal/modal_examples.md` | Modal code examples |
| `unsloth/unsloth_complete.md` | Full Unsloth docs + API reference |
| `unsloth/unsloth_api_reference.md` | Unsloth API reference |
| `ecosystem_complete.md` | All libraries combined |

You can attach any of these directly to Claude for complete context.

## Cursor MCP Integration

The MCP server is configured globally in `~/.cursor/mcp.json` and starts automatically when Cursor opens. It exposes 9 tools:

| Tool | What it does |
|------|-------------|
| `search_docs` | Semantic + keyword search across all docs |
| `get_api_reference` | Exact API lookup for any symbol |
| `get_module_docs` | Complete module documentation |
| `get_examples` | All code examples for a topic |
| `check_deprecations` | Check if a symbol is deprecated |
| `get_changelog` | Release notes between versions |
| `get_status` | Index stats and installed versions |
| `trigger_update` | Pull latest docs from inside Cursor |
| `get_full_docs` | Get compiled markdown content |

These tools are available in **every repo** you open in Cursor -- no need to run anything.

## Typical Workflow

1. You're working in another repo and need to use any of the 7 indexed libraries
2. Just ask Cursor naturally -- the MCP tools fire automatically
3. Periodically run `library-expert update` to pull the latest docs
4. That's it

## Architecture

The system clones 9 GitHub repositories, fetches web-hosted docs (llms.txt), processes MDX/RST/Markdown docs and Python source code through a pipeline that builds 4 indexes (vector, keyword, deprecation, cross-reference), then serves results through a query intelligence layer that classifies queries, runs dual retrieval, expands cross-references, checks deprecations, filters by version, and assembles context in optimal order for Claude.

Three doc format pipelines are supported:
- **mdx** -- LangChain, LangGraph, Deep Agents, React (MDX/Markdown from git repos)
- **rst** -- Django (reStructuredText from git repo)
- **llms_txt** -- Modal, Unsloth (fetched from web URL, no git repo needed)

## Index Stats (after init)

| Library | Chunks | Examples | Deprecations |
|---------|--------|----------|-------------|
| LangChain | 1,786 | 1,086 | 88 |
| LangGraph | 394 | 763 | 5 |
| Deep Agents | 127 | 215 | 0 |
| Django | 5,229 | 773 | 0 |
| React | 974 | 3,199 | 0 |
| Modal | 1,577 | 1,074 | 0 |
| Unsloth | 472 | 0 | 0 |
| **Total** | **10,559** | **7,110** | **93** |
