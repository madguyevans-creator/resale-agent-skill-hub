# Omni-Agent Guardrails — Configuration Guide

The `Omni-Agent-Guardrails.yaml` file is a client-agnostic system prompt that enforces the Smart Resale Agent's pipeline order, price shield safety, and audit requirements across any MCP-compatible LLM client.

## Quick Start

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "skillhub": {
      "command": "python3",
      "args": ["/Users/YOU/skillhub/broker_core/mcp_server.py"],
      "env": {
        "BROKER_MOCK_MODE": "true",
        "ANTHROPIC_API_KEY": "sk-ant-..."
      }
    }
  }
}
```

In Claude Desktop settings, set the system prompt to the contents of `Omni-Agent-Guardrails.yaml`'s `persona` section, or use a custom instructions field.

### Cursor

In Cursor Settings → MCP → Add new MCP server:

```json
{
  "mcpServers": {
    "skillhub": {
      "command": "python3",
      "args": ["/path/to/skillhub/broker_core/mcp_server.py"]
    }
  }
}
```

### Claude Code (CLI)

Claude Code can continue using the SKILL.md files directly:

```
/personal-broker → full pipeline
/broker-recognize → photo recognition
/broker-price → price research
```

Or connect to the MCP server via `.claude/mcp.json`.

## Guardrail Layers

| Layer | Enforces | Failure Mode |
|-------|----------|-------------|
| **Tool Routing** | Step 1→2→3→4→5 order, no skip | LLM tries to skip → guardrail prompt reminds |
| **Shield Protocol** | Price < floor → all actions blocked | `[SHIELD TRIPPED]` message, no publish |
| **Transparency Schema** | Every output carries audit reference | Missing audit → LLM appends it |
| **Auto-Execution** | Which actions skip confirmation | Delist + schedule auto-run; publish requires confirm |

## Customization

Edit `Omni-Agent-Guardrails.yaml` to adjust:
- `fuse_protocol.blocked_actions` — add/remove blocked operations
- `auto_execution.no_confirmation_needed` — change which actions auto-execute
- `xai_schema` — adjust required output fields
