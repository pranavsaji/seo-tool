# update-readme

Update README.md to reflect the current state of the project.

## Steps

1. **Check current build status** by scanning:
   - `seo_tool/tools/` — what tools exist (= what features are built)
   - `seo_tool/integrations/` — what API clients exist
   - `workflows/` — what SOPs exist
   - `plan.md` — what phases are planned vs. complete

2. **Update the Build Status table** — the most important section to keep current:
   - Mark phases as ✅ Complete, 🔄 In Progress, or ⏳ Planned
   - A phase is "Complete" only if all its core tools are implemented
   - A phase is "In Progress" if any of its tools exist but not all

3. **Update the Features table** if new capabilities were added:
   - Add new rows for new major features
   - Note which phase each feature belongs to with *(Phase N)*

4. **Update the API Keys table** if new integrations were added:
   - Add new rows for new required/optional API keys
   - Keep the "Minimum to get started" note accurate

5. **Update Quick Start commands** if the CLI changed:
   - Check `main.py` for the current set of commands
   - Update the `seo --help` examples

6. **Check for broken references**:
   - Every file path mentioned should exist
   - Every command shown should work with current `main.py`

## Rules
- README is user-facing — keep jargon-free, plain English throughout
- Lead with what the tool does for the user, not how it works
- The Quick Start section must be accurate enough that a new user can follow it cold
- Don't document implementation details (those go in CLAUDE.md)
- Keep the Architecture section at a high level — just enough to orient a contributor
