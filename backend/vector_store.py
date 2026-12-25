"""Qdrant stores a vector and the original page text for each PDF chunk."""
import asyncio
import os
from functools import lru_cache
from uuid import uuid5

from fastapi import HTTPException
from qdrant_client import AsyncQdrantClient, models

COLLECTION = "folio_gemini2_v1"
writes = asyncio.Lock()


@lru_cache
def database():
    return AsyncQdrantClient(
        url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
        api_key=os.getenv("QDRANT_API_KEY") or None,
        timeout=30,
        check_compatibility=False,
    )


def match_fields(**fields: str | int | bool):
    return models.Filter(must=[
        models.FieldCondition(key=key, match=models.MatchValue(value=value))
        for key, value in fields.items()
    ])


def required_payload(point: models.ScoredPoint | models.Record):
    if not point.payload:
        raise HTTPException(503, "Missing document metadata in Qdrant.")
    return point.payload


async def library_exists():
    return await database().collection_exists(COLLECTION)


async def search(question_vector, document_id=None):
    """Find the eight closest chunks in one PDF or across the library."""
    db = database()
    selected_pdf = None
    if document_id is not None:
        selected_pdf = match_fields(id=str(document_id))

    result = await db.query_points(
        COLLECTION,
        query=question_vector,
        query_filter=selected_pdf,
        limit=8,
        with_payload=True,
    )
    if not result.points:
        raise HTTPException(404, "No passages found. Refresh your library.")
    # A short slide title often introduces an example on the following page.
    passages = [required_payload(point) for point in result.points]
    for heading in passages[:3]:
        if len(heading["text"]) > 75 or heading["page"] >= heading["pages"]:
            continue
        next_page = heading["page"] + 1
        if any(p["id"] == heading["id"] and p["page"] == next_page for p in passages):
            continue
        same_document = match_fields(id=heading["id"], page=next_page)
        rows, _ = await db.scroll(COLLECTION, scroll_filter=same_document, limit=1,
                                  with_payload=True, with_vectors=False)
        if rows:
            passages.append(required_payload(rows[0]))
    return passages


async def contains(document_id):
    db = database()
    if not await library_exists():
        return False
    first_chunk_id = str(uuid5(document_id, "0"))
    matches = await db.retrieve(COLLECTION, [first_chunk_id], with_vectors=False)
    return bool(matches)


async def save(document_id, info, chunks, vectors):
    points = []
    for i, (page, text) in enumerate(chunks):
        # The first chunk doubles as the library entry for this file.
        metadata = dict(info, page=page, text=text, first=(i == 0))
        point = models.PointStruct(
            id=str(uuid5(document_id, str(i))),
            vector=vectors[i],
            payload=metadata,
        )
        points.append(point)

    db = database()
    async with writes:
        if not await db.collection_exists(COLLECTION):
            config = models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE)
            await db.create_collection(COLLECTION, vectors_config=config)
        await db.upsert(COLLECTION, points, wait=True)


async def documents():
    db = database()
    if not await library_exists():
        return []
    offset = None
    items = []
    while True:
        rows, offset = await db.scroll(
            COLLECTION, limit=100, offset=offset, with_vectors=False,
            scroll_filter=match_fields(first=True),
            with_payload=["id", "name", "pages", "chunks"]
        )
        items.extend(required_payload(row) for row in rows)
        if offset is None:
            return sorted(items, key=lambda x: x["name"].lower())


async def delete(document_id):
    selected_pdf = match_fields(id=str(document_id))
    async with writes:
        await database().delete(
            COLLECTION,
            points_selector=models.FilterSelector(filter=selected_pdf),
            wait=True,
        )
