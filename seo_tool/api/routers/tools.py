"""Tool execution endpoint — run any registered tool via HTTP."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.api.deps import get_session_factory, get_tools
from seo_tool.api.schemas import ToolRunRequest, ToolRunResponse
from seo_tool.core.base_tool import BaseTool

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.post("/run", response_model=ToolRunResponse)
async def run_tool(
    body: ToolRunRequest,
    tools: Annotated[dict[str, BaseTool], Depends(get_tools)],
) -> ToolRunResponse:
    """Execute a registered tool by name with the provided inputs."""
    tool = tools.get(body.tool_name)
    if tool is None:
        raise HTTPException(
            status_code=404,
            detail=f"No tool registered with name '{body.tool_name}'",
        )
    result = await tool.run(**body.inputs)
    return ToolRunResponse(
        success=result.success,
        data=result.data,
        error=result.error,
    )
