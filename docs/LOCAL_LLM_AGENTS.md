# Building and simulating models with a local LLM

Three ways to let a local model build, change and simulate SysML v2 models.
All of them use the studio's own tools, so what the model does is the same
thing a user could do by hand, and it can be checked and undone.

| Way | Best for | Runs |
|---|---|---|
| [Assistant tab](#1-the-assistant-tab-in-the-studio) | Working in the studio: ask, watch the model change, undo | Inside the web studio |
| [`sysml-agent` command](#2-the-sysml-agent-command) | Scripts and terminals, one-shot changes to a project file | A terminal |
| [Google ADK and other agent frameworks](#3-google-adk-and-other-agent-frameworks) | Your own agents, multi-agent workflows | Your agent process, through the MCP server |

VS Code extensions (Continue, Cline, Copilot Chat) are covered in
[LOCAL_LLM_VSCODE.md](LOCAL_LLM_VSCODE.md).

## Model servers

Any server with tool (function) calling works:

| Server | Provider setting | Default URL |
|---|---|---|
| [Ollama](https://ollama.com) | `ollama` | `http://localhost:11434` |
| Ollama's OpenAI-compatible API | `openai` | `http://localhost:11434/v1` |
| LM Studio | `openai` | `http://localhost:1234/v1` |
| llama.cpp server, vLLM, LocalAI | `openai` | the server's `/v1` URL |

Models that handle tool calling well: Qwen 2.5 / Qwen 3 (7B and up), Llama
3.1 / 3.3, Mistral Small, Granite 3. With Ollama:

```bash
ollama pull qwen2.5:7b
ollama serve            # if it is not already running
```

Small models choose tools better from a short list, so the assistant offers
a curated set: `core` (inspect, build parts, attributes, ports, connectors and
state machines, Model Check, simulation) or `extended` (adds requirements,
links, interfaces and stereotypes). Larger models do well with `extended`.

## 1. The Assistant tab in the studio

Start the studio (`sysml-web`) and open the **Assistant** tab (also under
**Advanced ▾ → Assistant**).

1. Choose the provider, server URL and model (**Models** lists what the
   server has), then **Apply**.
2. Type a request and press **Send** (Ctrl+Enter). Examples are offered on
   an empty chat, for instance:
   *"Add a Heater part with attribute temp = 20 and a state machine Off/Heating:
   'on' starts heating, temp rises by 5 every 10 s, and it switches off when
   temp >= 30. Verify it with a scenario."*
3. Each tool the assistant calls appears as a card; expand it to see the
   arguments and the result. The model tree updates as it builds.
4. Simulations the assistant runs appear in the **Simulation** tab.
5. **Undo** reverts everything one message did, in a single step
   ("Assistant: ..."). **New chat** forgets the conversation, not the model.

The settings can also come from environment variables when the studio starts:

```bash
SYSML_LLM_PROVIDER=ollama SYSML_LLM_MODEL=qwen2.5:7b sysml-web
```

| Variable | Meaning |
|---|---|
| `SYSML_LLM_PROVIDER` | `ollama` (default) or `openai` |
| `SYSML_LLM_BASE_URL` | server URL (default: the provider's local URL) |
| `SYSML_LLM_MODEL` | model name |
| `SYSML_LLM_TOOLSET` | `core` (default) or `extended` |
| `SYSML_LLM_API_KEY` | key for OpenAI-compatible servers that need one; never shown in the studio |
| `SYSML_LLM_ALLOW_REMOTE` | `1` to allow a model server on another machine |

**Safety.** The model server must be on this machine (a loopback address)
unless `SYSML_LLM_ALLOW_REMOTE=1` is set when the studio starts; the
settings form cannot change that, so a web page cannot redirect the studio to
another host. The assistant never gets tools that open, save, import or
export files, or that switch projects: it works on the open model only.

## 2. The `sysml-agent` command

```bash
# Interactive chat on a project file; /save writes it back, /tools lists the tools
sysml-agent examples/simulation/traffic_project.json --model qwen2.5:7b

# One request, then save the result to another file
sysml-agent model.json --model qwen2.5:7b \
    --prompt "Add a Fault state reached on 'overheat' and simulate it" --save model-v2.json

# Another server
sysml-agent --provider openai --base-url http://localhost:1234/v1 --list-models
```

The exit code is 0 when the request completed, 1 when the model server
failed or the assistant stopped without an answer, 2 for bad arguments.

## 3. Google ADK and other agent frameworks

Agent frameworks connect to the studio's **MCP server**
(`python -m mcp_server.server`, installed as `sysml-mcp`), which offers every
tool over stdio. [`examples/agents/adk_sysml_agent.py`](../examples/agents/adk_sysml_agent.py)
is a complete Google ADK agent that uses a local model through LiteLLM:

```bash
pip install google-adk litellm mcp
ollama pull qwen2.5:7b
python examples/agents/adk_sysml_agent.py "Build a Heater with Off/Heating states and simulate 60 s"
python examples/agents/adk_sysml_agent.py --project examples/simulation/traffic_project.json \
    "Simulate the traffic system for 2 minutes and report coverage"
```

Settings: `ADK_MODEL` (LiteLLM model name, default `ollama_chat/qwen2.5:7b`;
`openai/<name>` for an OpenAI-compatible server), `ADK_API_BASE`,
`ADK_API_KEY`.

The core of it:

```python
toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(command=sys.executable,
                                            args=["-m", "mcp_server.server"])),
    tool_filter=TOOLSETS["core"] + ["sysml_open_project", "sysml_save_project"],
)
agent = LlmAgent(name="sysml_modeler", model=LiteLlm(model="ollama_chat/qwen2.5:7b"),
                 instruction=SYSTEM_PROMPT, tools=[toolset])
```

It reuses the studio assistant's instructions (`sysml_agent.agent.SYSTEM_PROMPT`)
and tool list (`sysml_agent.toolset.TOOLSETS`). This example was verified
with google-adk 2.16 against the MCP server; ADK, LiteLLM and the MCP SDK are
not dependencies of this project.

The same MCP server works with other frameworks that speak MCP (LangGraph
with `langchain-mcp-adapters`, CrewAI, AutoGen, Claude Desktop, Claude Code)
using the same command.

## What the assistant can do

| Area | Tools (core set) |
|---|---|
| Inspect | `sysml_tree`, `sysml_list_elements`, `sysml_get_element`, `sysml_arch_tree` |
| Build | `sysml_new_architecture`, `sysml_create_element`, `sysml_add_component`, `sysml_add_port`, `sysml_connect_ports`, `sysml_set_property`, `sysml_rename_element`, `sysml_delete_element`, `sysml_import_sysml_text` |
| Behaviour | `sysml_attach_state_machine`, `sysml_add_state`, `sysml_add_transition` |
| Check | `sysml_model_check` |
| Simulate | `sysml_sim_start`, `sysml_sim_send`, `sysml_sim_set`, `sysml_sim_run`, `sysml_sim_status`, `sysml_sim_trace`, `sysml_sim_run_scenario` |

State machine syntax the model is told about: triggers (`start`,
`after 10 [s]`, `at 60`, `when temp >= 30`), guards over attributes and event
data, and actions (`count += 1; send Switch(on=true) to lamp; send Data(v=x) via port`).
See [SIMULATION_PLAN.md](SIMULATION_PLAN.md) for the full semantics.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Model server not reachable" | Start the server (`ollama serve`) or correct the URL |
| "The server has no models" | `ollama pull qwen2.5:7b` |
| The model answers in text instead of calling tools | Use a model with tool calling (see above); the assistant also recovers tool calls written as JSON text |
| Calls fail with "bad arguments" | Smaller models guess argument names; the error goes back to the model, which usually corrects itself. A larger model or the `core` tool set helps |
| "stopped after 12 rounds" | The request was too big for one message: split it into steps |
