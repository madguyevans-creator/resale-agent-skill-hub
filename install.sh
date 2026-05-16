#!/usr/bin/env bash
# SkillHub Installer — Multi-Platform Smart Resale Agent
# Usage:
#   ./install.sh              # Install everything
#   ./install.sh --all         # Same as above
#   ./install.sh broker-price  # Install a single skill
#   ./install.sh broker-fuse broker-card  # Install multiple skills
#   ./install.sh --list        # List available skills
#   ./install.sh --mcp-only    # Only configure MCP Server (Claude Desktop/Cursor)
#   ./install.sh --skills-only # Only install Claude Code skills
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$SCRIPT_DIR/skills"
CLAUDE_SKILLS_DIR="$HOME/.claude/skills"
BROKER_DIR="$HOME/.broker"
API_KEY_FILE="$BROKER_DIR/api_key"
CLAUDE_DESKTOP_CONFIG="$HOME/Library/Application Support/Claude/claude_desktop_config.json"
CURSOR_MCP_CONFIG="$HOME/.cursor/mcp.json"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

ALL_SKILLS=(
    "personal-broker"
    "broker-recognize"
    "broker-auth"
    "broker-price"
    "broker-card"
    "broker-schedule"
    "broker-fuse"
    "broker-delist"
)

SKILL_DESCRIPTIONS=(
    "Hub: Full 7-step resale pipeline orchestrator"
    "Step 1: Photo → structured product info (requires API key)"
    "Step 3: Bind platform accounts via browser login"
    "Step 2: Search platforms for comparable prices"
    "Step 4: Generate listing cards & auto-publish"
    "Step 5: Repricing interval & system scheduler"
    "Step 6: Price Shield — unbreachable price floor (GLOBAL INTERCEPTOR)"
    "Step 7: Auto-detect sale → delist all platforms"
)

SKILL_MCP_TOOLS=(
    "(Hub — orchestrates other tools)"
    "cognitive_intake"
    "platform_auth_trigger"
    "generate_xai_pricing"
    "execute_platform_action"
    "schedule_repricing"
    "fuse_gatekeeper"
    "execute_platform_action"
)

# ── Utilities ──────────────────────────────────────────────────────────

section() {
    echo ""
    echo -e "${BOLD}${CYAN}═══ $1 ═══${NC}"
}

success() {
    echo -e "  ${GREEN}✅${NC} $1"
}

warn() {
    echo -e "  ${YELLOW}⚠️${NC}  $1"
}

info() {
    echo -e "  ${CYAN}📋${NC} $1"
}

fail() {
    echo -e "  ${RED}❌${NC} $1"
}

# ── Detect environment ──────────────────────────────────────────────────

detect_env() {
    section "Detecting environment"

    HAS_CLAUDE_CODE=false
    HAS_CLAUDE_DESKTOP=false
    HAS_CURSOR=false
    HAS_PLAYWRIGHT=false

    # Check Claude Code
    if [ -d "$HOME/.claude" ]; then
        HAS_CLAUDE_CODE=true
        success "Claude Code detected (~/.claude)"
    else
        info "Claude Code not detected — skipping skills install"
    fi

    # Check Claude Desktop
    if [ -d "/Applications/Claude.app" ] || [ -d "$HOME/Applications/Claude.app" ]; then
        HAS_CLAUDE_DESKTOP=true
        success "Claude Desktop detected"
    else
        info "Claude Desktop not detected — skipping MCP config"
    fi

    # Check Cursor
    if [ -d "/Applications/Cursor.app" ] || [ -d "$HOME/Applications/Cursor.app" ]; then
        HAS_CURSOR=true
        success "Cursor detected"
    else
        info "Cursor not detected — skipping Cursor MCP config"
    fi

    # Check Playwright
    if python3 -c "import playwright" 2>/dev/null; then
        HAS_PLAYWRIGHT=true
        success "Playwright already installed"
    fi
}

# ── Install Python dependencies ─────────────────────────────────────────

install_deps() {
    section "Installing Python dependencies"

    info "Installing broker_core engine..."
    pip3 install -e "$SCRIPT_DIR" > /dev/null 2>&1
    success "broker_core engine installed"

    if [ "$HAS_PLAYWRIGHT" = false ]; then
        info "Installing Playwright (for platform auth)..."
        pip3 install playwright > /dev/null 2>&1
        python3 -m playwright install chromium > /dev/null 2>&1
        success "Playwright + Chromium installed"
    else
        success "Playwright already installed — skipped"
    fi
}

# ── Install skills ──────────────────────────────────────────────────────

install_skill() {
    local skill_name="$1"
    local skill_dir="$SKILLS_DIR/$skill_name"

    if [ ! -d "$skill_dir" ]; then
        fail "Skill not found: $skill_name"
        return 1
    fi

    mkdir -p "$CLAUDE_SKILLS_DIR"

    # Copy skill directory
    cp -r "$skill_dir" "$CLAUDE_SKILLS_DIR/"
    success "$skill_name installed"
}

install_skills_list() {
    local skills=("$@")
    if [ ${#skills[@]} -eq 0 ]; then
        skills=("${ALL_SKILLS[@]}")
    fi

    section "Installing Claude Code skills"
    mkdir -p "$CLAUDE_SKILLS_DIR"

    for skill in "${skills[@]}"; do
        install_skill "$skill"
    done

    info "Skills location: $CLAUDE_SKILLS_DIR"
}

# ── API key setup ───────────────────────────────────────────────────────

setup_api_key() {
    section "Anthropic API Key"

    # Check existing
    if [ -f "$API_KEY_FILE" ]; then
        local existing=$(cat "$API_KEY_FILE" | head -1)
        if [ -n "$existing" ] && [ "$existing" != "sk-ant-your-key-here" ]; then
            success "API key found in ~/.broker/api_key"
            return 0
        fi
    fi

    # Check env var
    if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
        success "API key found in environment (ANTHROPIC_API_KEY)"
        return 0
    fi

    warn "No API key found. Photo recognition (Step 1) will use mock data."
    echo ""
    echo -e "  ${BOLD}To enable real photo recognition:${NC}"
    echo "  1. Go to https://console.anthropic.com → API Keys"
    echo "  2. Create a key"
    echo "  3. Run: echo 'sk-ant-your-key' > ~/.broker/api_key"
    echo ""
    echo -e "  ${YELLOW}Without API key, mock mode works for all 6 other tools.${NC}"

    mkdir -p "$BROKER_DIR"
    echo "sk-ant-your-key-here" > "$API_KEY_FILE"
    info "Placeholder created at ~/.broker/api_key (replace with real key later)"
}

# ── MCP Configuration ───────────────────────────────────────────────────

configure_mcp_claude_desktop() {
    section "Configuring Claude Desktop MCP Server"

    local config_dir="$HOME/Library/Application Support/Claude"
    local config_file="$config_dir/claude_desktop_config.json"

    mkdir -p "$config_dir"

    local mcp_entry=$(cat <<MCP
{
    "skillhub": {
      "command": "$(which python3)",
      "args": ["$SCRIPT_DIR/broker_core/mcp_server.py"],
      "env": {
        "BROKER_MOCK_MODE": "true"
      }
    }
MCP
)

    if [ -f "$config_file" ]; then
        # Existing config: merge mcpServers key
        python3 -c "
import json, sys
with open('$config_file') as f:
    config = json.load(f)
config.setdefault('mcpServers', {})
config['mcpServers']['skillhub'] = {
    'command': '$(which python3)',
    'args': ['$SCRIPT_DIR/broker_core/mcp_server.py'],
    'env': {'BROKER_MOCK_MODE': 'true'}
}
with open('$config_file', 'w') as f:
    json.dump(config, f, indent=2)
print('MCP server added to existing config')
" 2>/dev/null && success "Claude Desktop MCP configured (merged with existing config)" || {
            warn "Could not auto-merge config. Add manually:"
            echo ""
            echo "  Edit: $config_file"
            echo "  Add under \"mcpServers\": $mcp_entry"
        }
    else
        # New config
        cat > "$config_file" <<EOF
{
  "mcpServers": {
    "skillhub": {
      "command": "$(which python3)",
      "args": ["$SCRIPT_DIR/broker_core/mcp_server.py"],
      "env": {
        "BROKER_MOCK_MODE": "true"
      }
    }
  }
}
EOF
        success "Claude Desktop MCP config created"
    fi
}

configure_mcp_cursor() {
    section "Configuring Cursor MCP"

    mkdir -p "$HOME/.cursor"

    if [ -f "$CURSOR_MCP_CONFIG" ]; then
        python3 -c "
import json
with open('$CURSOR_MCP_CONFIG') as f:
    config = json.load(f)
config.setdefault('mcpServers', {})
config['mcpServers']['skillhub'] = {
    'command': '$(which python3)',
    'args': ['$SCRIPT_DIR/broker_core/mcp_server.py']
}
with open('$CURSOR_MCP_CONFIG', 'w') as f:
    json.dump(config, f, indent=2)
" 2>/dev/null && success "Cursor MCP configured" || warn "Could not auto-configure Cursor MCP"
    else
        cat > "$CURSOR_MCP_CONFIG" <<EOF
{
  "mcpServers": {
    "skillhub": {
      "command": "$(which python3)",
      "args": ["$SCRIPT_DIR/broker_core/mcp_server.py"]
    }
  }
}
EOF
        success "Cursor MCP config created"
    fi
}

configure_mcp() {
    if [ "$HAS_CLAUDE_DESKTOP" = true ]; then
        configure_mcp_claude_desktop
    fi

    if [ "$HAS_CURSOR" = true ]; then
        configure_mcp_cursor
    fi

    if [ "$HAS_CLAUDE_DESKTOP" = false ] && [ "$HAS_CURSOR" = false ]; then
        section "MCP Configuration"
        info "No MCP-compatible desktop client detected."
        info "If you install Claude Desktop or Cursor later, re-run: ./install.sh --mcp-only"
    fi
}

# ── List skills ─────────────────────────────────────────────────────────

list_skills() {
    echo ""
    echo -e "${BOLD}Available Skills:${NC}"
    echo ""
    for i in "${!ALL_SKILLS[@]}"; do
        local name="${ALL_SKILLS[$i]}"
        local desc="${SKILL_DESCRIPTIONS[$i]}"
        local mcp="${SKILL_MCP_TOOLS[$i]}"
        printf "  ${GREEN}%-22s${NC} %s\n" "$name" "$desc"
        printf "  %-22s ${YELLOW}MCP tool: %s${NC}\n" "" "$mcp"
        echo ""
    done
    echo -e "Usage: ${BOLD}./install.sh${NC}           # install everything"
    echo -e "       ${BOLD}./install.sh skill-name${NC}  # install one skill"
    echo ""
}

# ── Print usage guide ───────────────────────────────────────────────────

print_usage_guide() {
    section "Installation complete"

    echo ""
    echo -e "  ${BOLD}🚀 How to use:${NC}"
    echo ""

    if [ "$HAS_CLAUDE_DESKTOP" = true ]; then
        echo -e "  ${BOLD}Claude Desktop:${NC}"
        echo "    1. Restart Claude Desktop (Cmd+Q then reopen)"
        echo "    2. Say: \"帮我卖掉这件东西\" + upload a photo"
        echo "    3. Claude will auto-call 7 MCP tools in order"
        echo ""
    fi

    if [ "$HAS_CLAUDE_CODE" = true ]; then
        echo -e "  ${BOLD}Claude Code CLI:${NC}"
        echo "    Open Claude Code and type:"
        echo "    /personal-broker  → Full pipeline"
        echo "    /broker-recognize  → Identify product from photo"
        echo "    /broker-price      → Research market prices"
        echo "    /broker-fuse       → Set floor price"
        echo "    /broker-auth       → Bind platform accounts"
        echo ""
    fi

    if [ "$HAS_CURSOR" = true ]; then
        echo -e "  ${BOLD}Cursor:${NC}"
        echo "    Restart Cursor. AI will auto-discover MCP tools."
        echo ""
    fi

    echo -e "  ${BOLD}Default: Mock mode${NC} — everything works without platform accounts"
    echo -e "  ${BOLD}Real mode:${NC} export BROKER_MOCK_MODE=false"
    echo ""
    echo -e "  ${BOLD}API key for photo recognition:${NC}"
    echo "    echo 'sk-ant-your-key' > ~/.broker/api_key"
    echo ""
    echo -e "  ${BOLD}Audit trail:${NC} ~/.broker/audit.jsonl"
    echo ""
    echo -e "  ${GREEN}Questions?${NC} github.com/madguyevans-creator/skillhub/issues"
    echo ""
}

# ═══════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════

echo ""
echo -e "${BOLD}${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${BOLD}${CYAN}║   SkillHub — Smart Resale Agent         ║${NC}"
echo -e "${BOLD}${CYAN}║   Multi-Platform C2C Resale Tool        ║${NC}"
echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════╝${NC}"

# Parse arguments
INSTALL_SKILLS=true
INSTALL_MCP=true
SELECTED_SKILLS=()

if [ $# -eq 0 ]; then
    # Default: install everything
    SELECTED_SKILLS=("${ALL_SKILLS[@]}")
elif [ "$1" = "--list" ]; then
    list_skills
    exit 0
elif [ "$1" = "--mcp-only" ]; then
    INSTALL_SKILLS=false
    INSTALL_MCP=true
elif [ "$1" = "--skills-only" ]; then
    INSTALL_SKILLS=true
    INSTALL_MCP=false
    SELECTED_SKILLS=("${ALL_SKILLS[@]}")
elif [ "$1" = "--all" ]; then
    SELECTED_SKILLS=("${ALL_SKILLS[@]}")
else
    # Specific skills
    VALID=true
    for arg in "$@"; do
        found=false
        for skill in "${ALL_SKILLS[@]}"; do
            if [ "$arg" = "$skill" ]; then
                SELECTED_SKILLS+=("$arg")
                found=true
                break
            fi
        done
        if [ "$found" = false ]; then
            fail "Unknown skill: $arg"
            VALID=false
        fi
    done
    if [ "$VALID" = false ]; then
        echo ""
        echo "Run './install.sh --list' to see available skills."
        exit 1
    fi
fi

# Execute
detect_env

if [ "$INSTALL_SKILLS" = true ] && [ ${#SELECTED_SKILLS[@]} -gt 0 ]; then
    install_deps
    install_skills_list "${SELECTED_SKILLS[@]}"
fi

if [ "$INSTALL_MCP" = true ]; then
    configure_mcp
fi

setup_api_key
print_usage_guide
