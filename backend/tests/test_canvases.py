"""Saving and loading canvases."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base

P = "/api/v1/projects"
DOC = {
    "nodes": [{"id": "a", "position": {"x": 1.5, "y": 2}, "data": {"label": "API"}}],
    "edges": [{"id": "e", "source": "a", "target": "a"}],
    "view": {"moved": {"frame:data": {"x": 1, "y": 2}}, "hidden": True},
}


async def _create(client: AsyncClient, name: str = "Shop") -> dict:
    res = await client.post(f"{P}/canvases", json={"name": name, "document": DOC})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.asyncio
async def test_round_trip_and_listing(async_client: AsyncClient) -> None:
    saved = await _create(async_client)
    got = (await async_client.get(f"{P}/{saved['project_id']}/canvas")).json()
    assert got["document"] == DOC
    assert (got["revision"], got["name"]) == (1, "Shop")
    (listed,) = (await async_client.get(P)).json()
    assert (listed["name"], listed["has_canvas"]) == ("Shop", True)
    assert listed["versions_count"] == 0


@pytest.mark.asyncio
async def test_update_renames_and_rejects_stale_saves(
    async_client: AsyncClient,
) -> None:
    url = f"{P}/{(await _create(async_client))['project_id']}/canvas"
    body = {"name": "  New \n name ", "document": DOC, "base_revision": 1}
    first = await async_client.put(url, json=body)
    assert first.status_code == 200
    assert (first.json()["revision"], first.json()["name"]) == (2, "New name")
    stale = {"name": "Lost", "document": {"nodes": [], "edges": []}}
    for extra in ({"base_revision": 1}, {}):
        res = await async_client.put(url, json={**stale, **extra})
        assert res.status_code == 409
    got = (await async_client.get(url)).json()
    assert got["name"] == "New name" and got["document"] == DOC


@pytest.mark.asyncio
async def test_first_canvas_of_a_generated_project(async_client: AsyncClient) -> None:
    project = (await async_client.post(P, json={"name": "Generated"})).json()
    assert project["has_canvas"] is False
    url = f"{P}/{project['id']}/canvas"
    assert (await async_client.get(url)).status_code == 404
    body = {"name": "Generated", "document": DOC, "design_version": 3}
    assert (await async_client.put(url, json=body)).json()["revision"] == 1
    assert (await async_client.get(url)).json()["design_version"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "document",
    [
        {"nodes": [{"id": "a"}, {"id": "a"}], "edges": []},
        {"nodes": [{"x": 1}], "edges": []},
        {"nodes": [{"id": "a", "t": "\u0000"}], "edges": []},
        {"nodes": [{"id": "a", "t": "x" * 6_100_000}], "edges": []},
        {"nodes": "no", "edges": []},
    ],
    ids=["duplicate", "no-id", "nul", "huge", "not-a-list"],
)
async def test_bad_documents_are_refused(
    async_client: AsyncClient, document: dict
) -> None:
    body = {"name": "x", "document": document}
    res = await async_client.post(f"{P}/canvases", json=body)
    assert res.status_code == 422
    assert (await async_client.get(P)).json() == []


@pytest.mark.asyncio
async def test_unknown_project_and_blank_name(async_client: AsyncClient) -> None:
    body = {"name": "x", "document": DOC}
    missing = f"{P}/{uuid.uuid4()}/canvas"
    assert (await async_client.put(missing, json=body)).status_code == 404
    res = await async_client.post(f"{P}/canvases", json={**body, "name": "  "})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_delete_removes_one_project_and_everything_it_owns(
    async_client: AsyncClient, test_db: AsyncSession
) -> None:
    keep = await _create(async_client, "Keep")
    gone = await _create(async_client, "Gone")
    for project in (keep, gone):
        res = await async_client.post(
            f"{P}/{project['project_id']}/plan",
            json={"app_description": "A video platform", "requirements": {}},
        )
        assert res.status_code == 201, res.text
    children = [
        m for m in Base.registry.mappers
        if m.local_table.name
        in {
            "projects", "project_canvases", "requirements", "designs",
            "design_nodes", "design_edges", "node_evidence", "validation_issues",
        }
    ]

    async def counts() -> dict[str, int]:
        return {
            m.local_table.name: (
                await test_db.execute(select(func.count()).select_from(m.local_table))
            ).scalar_one()
            for m in children
        }

    before = await counts()
    res = await async_client.delete(f"{P}/{gone['project_id']}")
    assert res.status_code == 200
    # Two identical projects existed, so exactly half of every table remains.
    assert await counts() == {name: n // 2 for name, n in before.items()}
    assert before["design_nodes"] and before["designs"] == 2
    assert [p["name"] for p in (await async_client.get(P)).json()] == ["Keep"]
    assert (await async_client.get(f"{P}/{keep['project_id']}/canvas")).status_code == 200
    assert (await async_client.delete(f"{P}/{gone['project_id']}")).status_code == 404
    assert (await async_client.delete(f"{P}/not-an-id")).status_code == 422
