# Pedix MCP server

Pedix's pediatric triage ontology (PedOnto, built on WHO IMCI) as an [MCP](https://modelcontextprotocol.io) server.
Connect it to Claude Desktop or Claude Code and ask about a sick child: the assistant calls these tools and can show the
rules and WHO sources behind each urgency level.

**Every tool is read-only, deterministic and offline.** No language model, no database, no network, nothing stored.
It needs four small Python packages (no torch, no AWS): `pip install -r mcp_server/requirements.txt`.

| Tool | What it does |
|---|---|
| `triage_assess` | A parent's message (English or Vietnamese) plus the child's age gives the urgency floor (`emergency`, `urgent`, `soon`, `routine`, `self_care`), the rules and sources behind it, and the questions whose answer could raise it |
| `search_concepts` | Find findings, danger signs, medicines, classifications, rules and sources by name (tone marks optional) |
| `explain_concept` | Definition, parents, rules that use a concept and the sources behind it |
| `medicine_cautions` | Why a medicine should not be given at home to this child (age limits, conditions to avoid). Cautions only, never doses |
| `ontology_info` | Version, fingerprint, size and licence of the ontology |

## Connect it

Run once from the repository root: `pip install -r mcp_server/requirements.txt`

**Claude Desktop**: add to `claude_desktop_config.json` and restart (set `cwd` to your clone of the repository):

```json
{
  "mcpServers": {
    "pedix": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "/path/to/pedix"
    }
  }
}
```

**Claude Code**: from the repository root

```bash
claude mcp add pedix --scope user -- python -m mcp_server
```

Then try: *"My 2-month-old has a fever of 38.5 and feeds poorly. How urgent is this? Use Pedix."*

**Other clients, or a remote server**: `python -m mcp_server --transport streamable-http --host 127.0.0.1 --port 8765`
(there is no authentication, so keep it on localhost).

## How to read the answers

- `urgency` is a **floor** from the rules, not a diagnosis. `status: "needs_more_information"` with `urgency: null` means the
  message does not give the rules enough to decide. That is **not** "safe".
- `status: "needs_age"` means the age is missing: pass `age_days`, `age_months` or `age_years` (months count as 30 days).
  An explicit age beats an age written in the message.
- `next_questions` lists unknown findings whose answer could raise the urgency, with the level they could reach.
- Every rule carries its sources (title, publisher, licence, page). Data licence: CC BY-NC-SA 3.0 IGO (non-commercial).
- Inputs are validated: message up to 4000 characters, age between 0 and 18 years.

Pedix is an informational tool, not medical advice or a diagnosis. In an emergency call your local emergency number.

## Tests

`python -m pytest backend/tests/test_mcp_server.py` calls each tool, checks the input limits, that the tools are read-only,
and starts the real server over stdio with an MCP client.
