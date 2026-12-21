// Config snippets are plain text so a visitor can paste them as they are. /path/to/pedix is the folder of the cloned repo.
export const CLAUDE_DESKTOP_CONFIG = `{
  "mcpServers": {
    "pedix": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "/path/to/pedix"
    }
  }
}`
export const CLAUDE_CODE_COMMAND = 'claude mcp add pedix --scope user -- python -m mcp_server'
export const INSTALL_COMMAND = 'pip install -r mcp_server/requirements.txt'

export const MCP_TOOLS = ['triage_assess', 'search_concepts', 'explain_concept', 'medicine_cautions', 'ontology_info']
