import io
import os
from asyncio import Semaphore

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException


MAX_DOCUMENT_BYTES = 1024 * 1024
MAX_MULTIPART_OVERHEAD = 64 * 1024


class DocumentLimitExceeded(ValueError):
    """The document exceeds a limit for synchronous ingestion."""


class BoundedText(io.StringIO):
    def write(self, text: str) -> int:
        if self.tell() + len(text) > MAX_DOCUMENT_BYTES:
            raise DocumentLimitExceeded("Extracted text exceeds the synchronous ingestion limit")
        return super().write(text)


def document_limit() -> int:
    configured = int(os.getenv("MAX_UPLOAD_SIZE_BYTES", str(MAX_DOCUMENT_BYTES)))
    if configured <= 0:
        raise ValueError("MAX_UPLOAD_SIZE_BYTES must be positive")
    return min(configured, MAX_DOCUMENT_BYTES)


class BoundedUploadRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()
        slots = Semaphore(2)

        async def bounded(request: Request):
            try:
                limit = document_limit()
            except ValueError as exc:
                raise HTTPException(500, "Upload size limit is misconfigured") from exc

            body_limit = limit + MAX_MULTIPART_OVERHEAD
            detail = f"Multipart request exceeds {body_limit} bytes"
            content_length = request.headers.get("content-length", "")
            if content_length.isascii() and content_length.isdecimal():
                digits = content_length.lstrip("0") or "0"
                if len(digits) > len(str(body_limit)) or int(digits) > body_limit:
                    raise HTTPException(413, detail)

            if slots.locked():
                raise HTTPException(503, "Upload capacity reached", headers={"Retry-After": "1"})

            received = 0
            too_large = False

            async def receive():
                nonlocal received, too_large
                message = await request.receive()
                if message["type"] == "http.disconnect":
                    # Starlette closes partially spooled files on multipart errors.
                    raise MultiPartException("Upload interrupted")
                received += len(message.get("body", b""))
                if received > body_limit:
                    too_large = True
                    raise MultiPartException(detail)
                return message

            async with slots:
                try:
                    return await handle(Request(request.scope, receive))
                except StarletteHTTPException as exc:
                    if too_large:
                        raise HTTPException(413, detail) from exc
                    raise

        return bounded
