"""Strict in-memory multipart/form-data parser for audio uploads.

Starlette's default MultiPartParser writes file parts to SpooledTemporaryFile,
whose spool_max_size is only a memory-to-disk rollover threshold rather than an
upload size limit: any upload exceeding spool_max_size rolls over to disk
before route handlers run.

This module parses multipart/form-data directly in memory using
python-multipart's MultipartParser and io.BytesIO, enforcing size limits on
both the raw streamed body and each individual part without ever creating a
SpooledTemporaryFile or temporary disk file.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
import codecs
import io
from typing import TYPE_CHECKING, Any

from fastapi import Request, Response
from fastapi.routing import APIRoute
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.datastructures import FormData, Headers, UploadFile

if TYPE_CHECKING:
    from python_multipart.multipart import MultipartCallbacks

from app.core.config import get_settings
from app.core.exceptions import AppError, AudioTooLargeError

# Allowance for multipart boundaries, part headers, filenames, and CRLFs around
# a valid max_audio_bytes file payload.
MULTIPART_OVERHEAD_BYTES = 64 * 1024  # 64 KiB
MAX_MULTIPART_FILES = 1
MAX_MULTIPART_FIELDS = 16
MAX_NON_FILE_FIELD_BYTES = 16 * 1024  # 16 KiB
MAX_HEADER_COUNT = 8
MAX_HEADER_SIZE = 4224


def _user_safe_decode(src: bytes | bytearray, codec: str) -> str:
    try:
        return src.decode(codec)
    except (UnicodeDecodeError, LookupError):
        return src.decode("latin-1")


def _parse_single_content_length(headers: Headers) -> int | None:
    """Return a non-negative Content-Length when exactly one valid header exists."""
    values = headers.getlist("content-length")
    if len(values) != 1:
        return None
    try:
        parsed = int(values[0].strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


async def parse_in_memory_multipart(
    request: Request,
    *,
    max_file_bytes: int,
) -> FormData:
    """Parse a multipart upload strictly in memory with streaming byte caps.

    Enforces limits without relying exclusively on Content-Length (handles
    missing, chunked, and understated Content-Length headers).
    """
    content_type, params = parse_options_header(request.headers.get("content-type"))
    if content_type != b"multipart/form-data":
        # Non-multipart bodies are not consumed; route validation yields 422.
        return FormData([])

    raw_charset = params.get(b"charset", b"utf-8")
    charset_name = (
        raw_charset.decode("latin-1") if isinstance(raw_charset, bytes) else raw_charset
    )
    try:
        charset = codecs.lookup(charset_name).name
    except LookupError:
        charset = "latin-1"

    boundary = params.get(b"boundary")
    if not boundary:
        raise AppError(
            status_code=400,
            code="INVALID_MULTIPART",
            message="Missing boundary in multipart upload.",
        )

    raw_limit = max_file_bytes + MULTIPART_OVERHEAD_BYTES
    # Fast-reject optimization only; streaming byte counting below is authoritative.
    content_length = _parse_single_content_length(request.headers)
    if content_length is not None and content_length > raw_limit:
        raise AudioTooLargeError(max_file_bytes)

    items: list[tuple[str, str | UploadFile]] = []
    files_to_close_on_error: list[io.BytesIO] = []
    current_files = 0
    current_fields = 0

    content_disposition: bytes | None = None
    field_name = ""
    filename = ""
    item_headers: list[tuple[bytes, bytes]] = []
    header_name = bytearray()
    header_value = bytearray()
    current_field_data = bytearray()
    current_file: io.BytesIO | None = None
    current_file_size = 0

    def on_part_begin() -> None:
        nonlocal content_disposition, field_name, filename, item_headers
        nonlocal header_name, header_value, current_field_data
        nonlocal current_file, current_file_size
        content_disposition = None
        field_name = ""
        filename = ""
        item_headers = []
        header_name = bytearray()
        header_value = bytearray()
        current_field_data = bytearray()
        current_file = None
        current_file_size = 0

    def on_header_field(data: bytes, start: int, end: int) -> None:
        header_name.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        header_value.extend(data[start:end])

    def on_header_end() -> None:
        nonlocal content_disposition
        name_bytes = bytes(header_name).lower()
        value_bytes = bytes(header_value)
        if name_bytes == b"content-disposition":
            content_disposition = value_bytes
        item_headers.append((name_bytes, value_bytes))
        header_name.clear()
        header_value.clear()

    def on_headers_finished() -> None:
        nonlocal field_name, filename, current_files, current_fields, current_file
        _, options = parse_options_header(content_disposition)
        raw_name = options.get(b"name")
        if raw_name is None:
            raise AppError(
                status_code=400,
                code="INVALID_MULTIPART",
                message='The Content-Disposition header field "name" must be provided.',
            )
        field_name = _user_safe_decode(raw_name, charset)
        if b"filename" in options:
            current_files += 1
            if current_files > MAX_MULTIPART_FILES:
                raise AppError(
                    status_code=400,
                    code="INVALID_MULTIPART",
                    message="Only one file upload is allowed per request.",
                )
            filename = _user_safe_decode(options[b"filename"], charset)
            buffer = io.BytesIO()
            files_to_close_on_error.append(buffer)
            current_file = buffer
        else:
            current_fields += 1
            if current_fields > MAX_MULTIPART_FIELDS:
                raise AppError(
                    status_code=400,
                    code="INVALID_MULTIPART",
                    message="Too many form fields in upload request.",
                )
            current_file = None

    def on_part_data(data: bytes, start: int, end: int) -> None:
        nonlocal current_file_size
        chunk_len = end - start
        if current_file is None:
            if len(current_field_data) + chunk_len > MAX_NON_FILE_FIELD_BYTES:
                raise AppError(
                    status_code=400,
                    code="INVALID_MULTIPART",
                    message="Form field exceeds maximum allowed size.",
                )
            current_field_data.extend(data[start:end])
        else:
            if current_file_size + chunk_len > max_file_bytes:
                raise AudioTooLargeError(max_file_bytes)
            current_file.write(data[start:end])
            current_file_size += chunk_len

    def on_part_end() -> None:
        if current_file is None:
            items.append((field_name, _user_safe_decode(current_field_data, charset)))
        else:
            current_file.seek(0)
            items.append(
                (
                    field_name,
                    UploadFile(
                        file=current_file,
                        size=current_file_size,
                        filename=filename,
                        headers=Headers(raw=item_headers),
                    ),
                )
            )

    def on_end() -> None:
        pass

    callbacks: MultipartCallbacks = {
        "on_part_begin": on_part_begin,
        "on_part_data": on_part_data,
        "on_part_end": on_part_end,
        "on_header_field": on_header_field,
        "on_header_value": on_header_value,
        "on_header_end": on_header_end,
        "on_headers_finished": on_headers_finished,
        "on_end": on_end,
    }

    total_body_bytes = 0
    try:
        # Leave parser.max_size unbounded so oversized bodies raise AudioTooLargeError
        # immediately rather than being silently truncated by MultipartParser.write().
        parser = MultipartParser(
            boundary,
            callbacks,
            max_header_count=MAX_HEADER_COUNT,
            max_header_size=MAX_HEADER_SIZE,
        )
        async for chunk in request.stream():
            if not chunk:
                continue
            total_body_bytes += len(chunk)
            if total_body_bytes > raw_limit:
                raise AudioTooLargeError(max_file_bytes)
            parser.write(chunk)
        parser.finalize()
    except FormParserError as exc:
        for buf in files_to_close_on_error:
            buf.close()
        raise AppError(
            status_code=400,
            code="INVALID_MULTIPART",
            message="Invalid multipart upload.",
        ) from exc
    except BaseException:
        for buf in files_to_close_on_error:
            buf.close()
        raise

    return FormData(items)


class InMemoryMultipartRoute(APIRoute):
    """APIRoute that populates request._form strictly in memory before FastAPI runs.

    Verified against Starlette 1.10.0 Request._get_form(), which returns self._form
    immediately when already populated, bypassing MultiPartParser and
    SpooledTemporaryFile completely. Regression tests assert MultiPartParser is
    never invoked and SpooledTemporaryFile/TemporaryFile are never created.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_handler = super().get_route_handler()

        async def guarded_handler(request: Request) -> Response:
            if request.method == "POST":
                max_audio_bytes = get_settings().max_audio_bytes
                request._form = await parse_in_memory_multipart(  # noqa: SLF001
                    request,
                    max_file_bytes=max_audio_bytes,
                )
            return await original_handler(request)

        return guarded_handler
