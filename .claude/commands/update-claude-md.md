# update-claude-md

Update CLAUDE.md to reflect the current state of the codebase.

## Steps

1. **Scan the codebase** to understand current state:
   - Read `seo_tool/__init__.py` for version
   - List all files in `seo_tool/tools/` to find all registered tools
   - List all files in `seo_tool/integrations/` to find all clients
   - List all files in `workflows/` to find all SOPs
   - Read `seo_tool/tools/__init__.py` for the current TOOL_REGISTRY
   - Check `plan.md` for phase status

2. **Identify what has changed** since the last CLAUDE.md write:
   - New tools added → update "Adding a New Tool" registry note and package structure
   - New integrations → update integrations table and package structure
   - New workflows → update workflow list
   - Phase completion → update "Current Build Status" section
   - New CLI commands → update "Key Commands" section
   - New required API keys → update "API Keys Required" table

3. **Update CLAUDE.md** with surgical edits — only change what has actually changed:
   - Do NOT rewrite sections that are still accurate
   - DO update the package structure tree if new files exist
   - DO update the build status table when a phase completes
   - DO update TOOL_REGISTRY instructions if the pattern changed
   - DO update the API keys table if new integrations were added

4. **Verify accuracy**: After editing, confirm every file path mentioned in CLAUDE.md actually exists.

## Rules
- Keep CLAUDE.md under 150 lines — every line is loaded into every session
- Never describe what code does (it's self-documenting) — only explain non-obvious WHY decisions
- Use present tense, not past ("adds" not "added")
- The "Design Principles" section should only change if a fundamental architecture decision changed
