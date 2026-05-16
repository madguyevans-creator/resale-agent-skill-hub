# MCP Client Setup Guide

Connect the SkillHub Smart Resale Agent to any MCP-compatible LLM client.

## What You Get

7 MCP tools that implement the full C2C resale pipeline:

| Tool | Step | Function |
|------|------|----------|
| `cognitive_intake` | 1 | Photo → product info (brand, model, condition) |
| `generate_xai_pricing` | 2 | Search platforms → price report with rationale |
| `fuse_gatekeeper` | 3 | **MANDATORY GATE** — validate against floor price |
| `execute_platform_action` | 4 | Publish / delist / repricing / check status |
| `schedule_repricing` | 5 | Auto-schedule daily repricing checks |
| `audit_trail_query` | * | Immutable Transparency Log |
| `platform_auth_trigger` | Pre | Bind platform accounts via browser login |

---

## Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS):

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

Then add the following as **Custom Instructions** in Claude Desktop settings:

```
You are a Multi-Platform Smart Resale Agent. Follow the tool routing:
1. When user wants to sell: call cognitive_intake FIRST
2. After product info: call generate_xai_pricing
3. After pricing: MUST call fuse_gatekeeper — if blocked, STOP
4. User confirms → call execute_platform_action(publish)
5. After publish: call schedule_repricing
6. Every step: call audit_trail_query

If fuse_gatekeeper returns blocked=true, output:
"[SHIELD TRIPPED] Asset protection triggered. Price below floor. Action cancelled."
```

---

## Cursor

In Cursor → Settings → MCP → Add new MCP server:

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

---

## Claude Code (CLI)

Continue using the 7 built-in skills:

```
/personal-broker    → Full pipeline
/broker-recognize   → Photo recognition  
/broker-price       → Price research
/broker-fuse        → Set fuse
/broker-card        → Generate + publish
/broker-schedule    → Repricing interval
/broker-delist      → Auto-delist
```

Or connect via the MCP server by adding to `~/.claude/claude_desktop_config.json`.

---

## VS Code / Continue / Other

Any MCP-compatible client can connect. Point it to:

```
command: python3
args: ["/path/to/skillhub/broker_core/mcp_server.py"]
```

The server speaks standard JSON-RPC 2.0 over stdio.

---

## Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `BROKER_MOCK_MODE` | `true` | Mock data (safe) vs. real API calls |
| `ANTHROPIC_API_KEY` | — | Required for photo recognition (Step 1) |

---

## Testing the Server

Send test JSON-RPC messages:

```bash
echo '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' | BROKER_MOCK_MODE=true python3 broker_core/mcp_server.py
```
