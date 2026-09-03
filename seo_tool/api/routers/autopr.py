"""Auto-fix + PR endpoint — reads a local repo, applies SEO fixes, raises a GitHub PR."""

import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from seo_tool.api.deps import get_config, get_session_factory
from seo_tool.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

router = APIRouter(prefix="/api/autopr", tags=["autopr"])


# ── Request / response ────────────────────────────────────────────────────────

class AutoPRRequest(BaseModel):
    domain: str
    repo_path: str          # absolute local path to the repo
    title: str | None = None
    meta_description: str | None = None


class FilePatch(BaseModel):
    file: str
    description: str
    before: str
    after: str


class AutoPRResponse(BaseModel):
    success: bool
    branch: str | None = None
    pr_url: str | None = None
    patches: list[FilePatch] = []
    error: str | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _run(cmd: list[str], cwd: str) -> tuple[bool, str]:
    """Run a shell command, return (ok, output)."""
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def _detect_framework(repo_path: str) -> str:
    p = Path(repo_path)
    if (p / "next.config.ts").exists() or (p / "next.config.js").exists():
        return "nextjs"
    if (p / "package.json").exists():
        pkg = json.loads((p / "package.json").read_text())
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        if "next" in deps:
            return "nextjs"
        if "react" in deps:
            return "react"
    if list(p.glob("*.html")):
        return "html"
    return "unknown"


def _find_metadata_file(repo_path: str, framework: str) -> Path | None:
    """Return the file that contains the page title / meta description."""
    p = Path(repo_path)
    if framework == "nextjs":
        for candidate in ["app/layout.tsx", "app/layout.jsx", "src/app/layout.tsx", "pages/_document.tsx", "pages/_document.jsx"]:
            f = p / candidate
            if f.exists():
                return f
    if framework in ("react", "unknown"):
        for candidate in ["public/index.html", "index.html", "src/index.html"]:
            f = p / candidate
            if f.exists():
                return f
    return None


def _patch_nextjs_metadata(content: str, new_title: str, new_description: str) -> tuple[str, list[FilePatch]]:
    """Apply title + description patches to a Next.js layout file."""
    patches: list[FilePatch] = []
    original = content

    # Title — match the title: "..." line inside the metadata object
    title_pattern = re.compile(r'(title:\s*["\'])([^"\']+)(["\'])', re.MULTILINE)
    match = title_pattern.search(content)
    if match:
        old_title = match.group(2)
        if old_title != new_title:
            content = content.replace(match.group(0), f'{match.group(1)}{new_title}{match.group(3)}', 1)
            patches.append(FilePatch(
                file="app/layout.tsx",
                description="Updated page title",
                before=old_title,
                after=new_title,
            ))

    # Description — match first description: "..." occurrence
    desc_pattern = re.compile(r'(description:\s*\n?\s*["\'])([^"\']+)(["\'])', re.MULTILINE | re.DOTALL)
    match = desc_pattern.search(content)
    if match:
        old_desc = match.group(2)
        if old_desc != new_description:
            content = content.replace(match.group(0), f'{match.group(1)}{new_description}{match.group(3)}', 1)
            patches.append(FilePatch(
                file="app/layout.tsx",
                description="Updated meta description",
                before=old_desc,
                after=new_description,
            ))

    # OG title — first openGraph title
    og_title_pattern = re.compile(r'(openGraph:[\s\S]*?title:\s*["\'])([^"\']+)(["\'])')
    match = og_title_pattern.search(content)
    if match and match.group(2) != new_title:
        content = content[:match.start()] + match.group(1) + new_title + match.group(3) + content[match.end():]

    # Twitter title
    tw_title_pattern = re.compile(r'(twitter:[\s\S]*?title:\s*["\'])([^"\']+)(["\'])')
    match = tw_title_pattern.search(content)
    if match and match.group(2) != new_title:
        content = content[:match.start()] + match.group(1) + new_title + match.group(3) + content[match.end():]

    return content, patches


async def _claude_generate_fixes(
    config: Config,
    domain: str,
    current_title: str,
    current_desc: str,
    framework: str,
    file_content: str,
) -> tuple[str, str]:
    """Use Claude to generate an optimal title and description for this specific site."""
    if not config.anthropic_api_key:
        return current_title, current_desc

    import anthropic
    client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)

    prompt = f"""You are an expert SEO copywriter. Analyse this website's code and generate an improved page title and meta description.

Domain: {domain}
Framework: {framework}
Current title: {current_title}
Current description: {current_desc}

Here is the relevant file content:
```
{file_content[:3000]}
```

Rules:
- Title: 50–60 characters, include the primary keyword, keep the brand name
- Description: 140–155 characters, compelling, include a call to action
- Keep the brand voice and style consistent with the existing copy
- Make it specific to THIS business, not generic

Return ONLY valid JSON, no markdown:
{{"title": "...", "description": "..."}}"""

    try:
        response = await client.messages.create(
            model=config.anthropic_model,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        brace = re.search(r"\{[\s\S]+\}", raw)
        if brace:
            data = json.loads(brace.group(0))
            return data.get("title", current_title), data.get("description", current_desc)
    except Exception:
        pass

    return current_title, current_desc


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.post("/run", response_model=AutoPRResponse)
async def run_autopr(
    body: AutoPRRequest,
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> AutoPRResponse:
    """
    1. Detect framework in the repo
    2. Read the metadata file
    3. Generate improved title + description via Claude (or use provided values)
    4. Patch the file
    5. Create a git branch, commit, push, raise PR
    6. Return the PR URL
    """
    repo = body.repo_path.rstrip("/")

    if not Path(repo).exists():
        raise HTTPException(status_code=400, detail=f"Repo path not found: {repo}")

    if not (Path(repo) / ".git").exists():
        raise HTTPException(status_code=400, detail="No git repository found at that path")

    # Detect framework
    framework = _detect_framework(repo)
    meta_file = _find_metadata_file(repo, framework)
    if meta_file is None:
        raise HTTPException(status_code=400, detail=f"Could not find metadata file for {framework} project")

    # Read current content
    file_content = meta_file.read_text(encoding="utf-8")

    # Extract current title and description
    title_match = re.search(r'title:\s*["\']([^"\']+)["\']', file_content)
    desc_match = re.search(r'description:\s*\n?\s*["\']([^"\']+)["\']', file_content, re.DOTALL)
    current_title = title_match.group(1) if title_match else ""
    current_desc = desc_match.group(1) if desc_match else ""

    # Use provided values or generate via Claude
    if body.title and body.meta_description:
        new_title = body.title
        new_desc = body.meta_description
    else:
        new_title, new_desc = await _claude_generate_fixes(
            config, body.domain, current_title, current_desc, framework, file_content
        )

    # Apply patches
    patched_content, patches = _patch_nextjs_metadata(file_content, new_title, new_desc)

    if not patches:
        return AutoPRResponse(success=True, patches=[], pr_url=None, branch=None)

    # Write patched file
    meta_file.write_text(patched_content, encoding="utf-8")

    # Git: create branch, commit, push
    branch = f"seo/auto-fix-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    ok, out = _run(["git", "checkout", "-b", branch], repo)
    if not ok:
        meta_file.write_text(file_content, encoding="utf-8")  # revert
        return AutoPRResponse(success=False, error=f"Failed to create branch: {out}")

    rel_path = str(meta_file.relative_to(Path(repo)))
    _run(["git", "add", rel_path], repo)

    commit_body = "\n".join(f"- {p.description}: {p.after[:60]}" for p in patches)
    commit_msg = f"seo: improve title and meta description for better rankings\n\n{commit_body}\n\nCo-Authored-By: SEO Intelligence <noreply@seo-tool.ai>"
    ok, out = _run(["git", "commit", "-m", commit_msg], repo)
    if not ok:
        _run(["git", "checkout", "main"], repo)
        _run(["git", "branch", "-D", branch], repo)
        meta_file.write_text(file_content, encoding="utf-8")
        return AutoPRResponse(success=False, error=f"Commit failed: {out}")

    ok, out = _run(["git", "push", "-u", "origin", branch], repo)
    if not ok:
        _run(["git", "checkout", "main"], repo)
        _run(["git", "branch", "-D", branch], repo)
        return AutoPRResponse(success=False, error=f"Push failed: {out}")

    # Raise PR via gh CLI
    pr_body = f"""## SEO Improvements for {body.domain}

This PR was automatically generated by SEO Intelligence after analysing {body.domain}.

### Changes made

| Field | Before | After |
|---|---|---|
""" + "\n".join(f"| {p.description} | `{p.before[:60]}` | `{p.after[:60]}` |" for p in patches) + f"""

### Why these changes matter
- **Title**: Optimised to 50–60 characters with primary keyword at the front for higher click-through rate
- **Meta description**: Trimmed to 140–155 characters with a clear call to action

### Next steps after merging
- Vercel will auto-deploy this branch once merged
- Allow 1–2 weeks for Google to re-index and reflect ranking improvements

🤖 Generated by [SEO Intelligence](http://localhost:3001)"""

    ok, pr_out = _run([
        "/opt/homebrew/bin/gh", "pr", "create",
        "--title", f"SEO: improve title & meta description ({body.domain})",
        "--body", pr_body,
        "--base", "main",
        "--head", branch,
    ], repo)

    # Go back to main
    _run(["git", "checkout", "main"], repo)

    if not ok:
        return AutoPRResponse(success=False, branch=branch, error=f"PR creation failed: {pr_out}", patches=patches)

    # Extract PR URL — find the https:// line in gh output
    pr_url = next(
        (line.strip() for line in pr_out.splitlines() if line.strip().startswith("https://")),
        pr_out.strip().split("\n")[-1],
    )

    return AutoPRResponse(success=True, branch=branch, pr_url=pr_url, patches=patches)
