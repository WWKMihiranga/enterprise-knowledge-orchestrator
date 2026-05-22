"""Pydantic schemas for the public REST API.

Matches docs/api-contract.md exactly.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class QueryOptions(BaseModel):
    max_iterations: int = Field(default=3, ge=1, le=5)
    include_sources: bool = True


class QueryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    session_id: str | None = None
    options: QueryOptions = Field(default_factory=QueryOptions)


class ChartSpec(BaseModel):
    type: Literal["bar", "line", "pie"]
    title: str
    x_axis: str | None = None
    y_axis: str | None = None
    series: list[str] = Field(default_factory=list)


class RAGFinding(BaseModel):
    source: str
    page: int | str | None = None
    snippet: str


class QueryData(BaseModel):
    sql_results: list[dict[str, Any]] = Field(default_factory=list)
    rag_findings: list[RAGFinding] = Field(default_factory=list)


class QueryMetadata(BaseModel):
    iterations: int
    confidence_score: float
    agents_used: list[str]
    duration_ms: int


class QueryResponse(BaseModel):
    status: Literal["success", "error"]
    session_id: str
    summary: str = ""
    key_findings: list[str] = Field(default_factory=list)
    data: QueryData = Field(default_factory=QueryData)
    charts: list[ChartSpec] = Field(default_factory=list)
    metadata: QueryMetadata | None = None


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    error_code: Literal["RATE_LIMIT", "AGENT_FAILURE", "INVALID_QUERY", "TIMEOUT", "INTERNAL"]
    message: str
