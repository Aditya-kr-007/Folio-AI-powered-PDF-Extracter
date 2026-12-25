"""Gemini has two jobs here: turning text into vectors and generating answers."""
import asyncio
import os
from functools import lru_cache

from fastapi import HTTPException
from openai import AsyncOpenAI, omit
from openai.types.chat import ChatCompletionMessageParam

# Keep at most three Gemini embedding requests in flight across all uploads.
BATCH_SIZE = 16
MAX_PARALLEL_BATCHES = 3
embedding_slots = asyncio.Semaphore(MAX_PARALLEL_BATCHES)


@lru_cache
def get_client():
    # Gemini accepts OpenAI-style requests at Google's endpoint.
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Set GEMINI_API_KEY in .env and restart.")
    return AsyncOpenAI(
        api_key=key,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        timeout=60,
        max_retries=1,
    )


async def generate(system_prompt: str, user_message: str, *, json_mode=False) -> str:
    """The system message sets the rules. The user message contains the task."""
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    reply = await get_client().chat.completions.create(
        model=os.getenv("CHAT_MODEL", "gemini-3.5-flash-lite"),
        messages=messages,
        response_format={"type": "json_object"} if json_mode else omit,
    )
    if not reply.choices or not reply.choices[0].message.content:
        raise HTTPException(502, "No answer returned. Try rephrasing.")
    return reply.choices[0].message.content


async def embed_question(question):
    """Use the same embedding model for questions and PDF chunks."""
    vectors = await embed([question])
    return vectors[0]


async def embed(texts):
    """Return one vector per text, preserving input order even for parallel batches."""
    vectors = []
    group_size = BATCH_SIZE * MAX_PARALLEL_BATCHES
    for start in range(0, len(texts), group_size):
        group = texts[start:start + group_size]
        requests = []
        for i in range(0, len(group), BATCH_SIZE):
            requests.append(embed_batch(group[i:i + BATCH_SIZE]))

        batches = await asyncio.gather(*requests)
        for batch in batches:
            vectors.extend(batch)
    return vectors


async def embed_batch(batch):
    async with embedding_slots:
        result = await get_client().embeddings.create(
            model="gemini-embedding-2", input=batch, encoding_format="float"
        )
        if len(result.data) != len(batch):
            raise HTTPException(502, "Incomplete embedding response. Please retry.")
        # Gemini can omit the zero index in its OpenAI-compatible response.
        if all(item.index is None for item in result.data):
            return [item.embedding for item in result.data]
        indexed = {item.index or 0: item.embedding for item in result.data}
        if set(indexed) != set(range(len(batch))):
            raise HTTPException(502, "Invalid embedding order returned by Gemini.")
        return [indexed[i] for i in range(len(batch))]
