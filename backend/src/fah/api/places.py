"""Places for requests that need much memory (spec 10 section 8; spec 13 section 1, "Memory").

A body is in memory from its first byte until its request ends, also when the rest never comes. A
request that waits here is cheap: nobody has asked for its body yet, and the server stops reading
after the first part of it.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import anyio
from fastapi import Depends, Request

from fah.api.common import ApiError
from fah.api.routes import user_id

WAIT = 25  # seconds a request waits before it is told to come back
# Who waits for which gate, the oldest first: user and path -> their newest request.
_queues: defaultdict[object, dict[tuple[int, str], Request]] = defaultdict(dict)
# One large body of each user on each path that takes one: user and path -> their place.
_own: defaultdict[tuple[int, str], threading.Lock] = defaultdict(threading.Lock)


@asynccontextmanager
async def inside(
    gate: threading.Lock | threading.BoundedSemaphore, request: Request
) -> AsyncIterator[None]:
    """Waits for the gate without a thread, so that the other pages go on. Who came first goes
    first. A newer request of the same user for the same thing takes the place of the older one:
    a page that was loaded anew has given that one up, and nobody would read its answer."""
    queue, key = _queues[gate], (user_id(request), request.url.path)
    queue[key] = request  # a dict keeps its order, also when a value is replaced
    end = time.monotonic() + WAIT
    try:
        while next(iter(queue.values())) is not request or not gate.acquire(blocking=False):
            await anyio.sleep(0.05)
            if queue.get(key) is not request or time.monotonic() > end:
                message = "another import is running; try again in a moment"
                raise ApiError(503, message, headers={"Retry-After": "10"})
    finally:
        if queue.get(key) is request:
            del queue[key]
    try:
        yield
    finally:
        gate.release()


async def own_place(request: Request) -> AsyncIterator[None]:
    """One for each user and path. Every path that may send more than the others (`MAX_BODIES` of
    `fah.api.app`) has it: however many bodies a user leaves unfinished there, one is in memory."""
    async with inside(_own[user_id(request), request.url.path], request):
        yield


# "function": the place is free before the answer is sent, so a client that reads it slowly keeps
# nobody waiting. A route names it before its `raw: RawBody`, or the body is read without a place.
OwnPlace = Annotated[None, Depends(own_place, scope="function")]
