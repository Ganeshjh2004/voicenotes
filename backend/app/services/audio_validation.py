"""In-memory audio format, size, container, and duration validation.

Reads audio bytes strictly from memory (io.BytesIO) with zero temporary disk
writes and zero FastAPI dependencies.
"""

import io
import math
import struct
import wave

from mutagen import MutagenError
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggflac import OggFLAC
from mutagen.oggopus import OggOpus
from mutagen.oggspeex import OggSpeex
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

from app.core.exceptions import (
    AudioTooLongError,
    AudioTooLargeError,
    InvalidAudioError,
    UnsupportedAudioFormatError,
)
from app.services.ai.base import AUDIO_CONTENT_TYPE_EXTENSIONS

# EBML / WebM element IDs
_EBML_HEADER_ID = 0x1A45DFA3
_SEGMENT_ID = 0x18538067
_INFO_ID = 0x1549A966
_TIMESTAMP_SCALE_ID = 0x2AD7B1
_DURATION_ID = 0x4489
_CLUSTER_ID = 0x1F43B675
_CLUSTER_TIMESTAMP_ID = 0xE7
_SIMPLE_BLOCK_ID = 0xA3
_BLOCK_GROUP_ID = 0xA0
_BLOCK_ID = 0xA1

_DEFAULT_TIMESTAMP_SCALE_NS = 1_000_000


def normalize_audio_content_type(content_type: str | None) -> str:
    """Normalize a MIME type header by stripping parameters and lowercasing."""
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _extract_wav_duration(audio_bytes: bytes) -> float | None:
    """Extract duration from WAV bytes using stdlib wave, falling back to mutagen."""
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            frame_rate = wf.getframerate()
            frame_count = wf.getnframes()
            if frame_rate > 0 and frame_count >= 0:
                return frame_count / frame_rate
    except (wave.Error, EOFError, ValueError, OSError):
        pass

    try:
        parsed = WAVE(io.BytesIO(audio_bytes))
        return float(parsed.info.length)
    except (MutagenError, AttributeError, ValueError, TypeError, OSError):
        return None


def _extract_ogg_duration(audio_bytes: bytes) -> float | None:
    """Extract duration from Ogg container bytes (Opus, Vorbis, Speex, or FLAC)."""
    for cls in (OggOpus, OggVorbis, OggSpeex, OggFLAC):
        try:
            parsed = cls(io.BytesIO(audio_bytes))
            if parsed.info is not None and parsed.info.length is not None:
                return float(parsed.info.length)
        except (MutagenError, AttributeError, ValueError, TypeError, OSError):
            continue
    return None


def _read_ebml_id(data: bytes, pos: int, end: int) -> tuple[int, int] | None:
    """Read a 1-to-4 byte EBML element ID keeping the leading marker bit."""
    if pos >= end:
        return None
    first = data[pos]
    if first == 0:
        return None
    mask = 0x80
    length = 1
    while length <= 4 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 4 or pos + length > end:
        return None
    element_id = int.from_bytes(data[pos : pos + length], "big")
    return element_id, pos + length


def _read_ebml_size(data: bytes, pos: int, end: int) -> tuple[int | None, int] | None:
    """Read a 1-to-8 byte EBML VINT size; returns None size for unknown/streaming length."""
    if pos >= end:
        return None
    first = data[pos]
    if first == 0:
        return None
    mask = 0x80
    length = 1
    while length <= 8 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 8 or pos + length > end:
        return None

    value = first & (mask - 1)
    for idx in range(1, length):
        value = (value << 8) | data[pos + idx]

    unknown_sentinel = (1 << (7 * length)) - 1
    if value == unknown_sentinel:
        return None, pos + length
    return value, pos + length


def _read_block_relative_timestamp(data: bytes, pos: int, end: int) -> int | None:
    """Read signed 16-bit relative timestamp from an EBML SimpleBlock or Block payload."""
    size_res = _read_ebml_size(data, pos, end)
    if size_res is None:
        return None
    _, ts_pos = size_res
    if ts_pos + 2 > end:
        return None
    return struct.unpack(">h", data[ts_pos : ts_pos + 2])[0]


def _extract_webm_duration(audio_bytes: bytes) -> float | None:
    """Extract duration in seconds from in-memory WebM/EBML bytes.

    Uses Segment->Info->Duration when present; otherwise scans Cluster timestamps
    and block relative timecodes (handles streaming MediaRecorder WebM files).
    """
    total_len = len(audio_bytes)
    header = _read_ebml_id(audio_bytes, 0, total_len)
    if header is None or header[0] != _EBML_HEADER_ID:
        return None

    header_size_res = _read_ebml_size(audio_bytes, header[1], total_len)
    if header_size_res is None or header_size_res[0] is None:
        return None
    header_size, header_payload_start = header_size_res
    pos = header_payload_start + header_size
    if pos > total_len:
        return None

    timestamp_scale_ns = _DEFAULT_TIMESTAMP_SCALE_NS
    info_duration_ticks: float | None = None
    max_cluster_tick: int | None = None

    while pos < total_len:
        el = _read_ebml_id(audio_bytes, pos, total_len)
        if el is None:
            break
        el_id, next_pos = el
        size_res = _read_ebml_size(audio_bytes, next_pos, total_len)
        if size_res is None:
            break
        el_size, payload_start = size_res
        if el_id != _SEGMENT_ID:
            if el_size is None:
                break
            pos = payload_start + el_size
            continue

        seg_end = min(payload_start + el_size, total_len) if el_size is not None else total_len
        seg_pos = payload_start
        while seg_pos < seg_end:
            sub = _read_ebml_id(audio_bytes, seg_pos, seg_end)
            if sub is None:
                break
            sub_id, sub_next = sub
            sub_size_res = _read_ebml_size(audio_bytes, sub_next, seg_end)
            if sub_size_res is None:
                break
            sub_size, sub_payload = sub_size_res
            sub_end = (
                min(sub_payload + sub_size, seg_end) if sub_size is not None else seg_end
            )

            if sub_id == _INFO_ID and sub_size is not None:
                info_pos = sub_payload
                while info_pos < sub_end:
                    i_el = _read_ebml_id(audio_bytes, info_pos, sub_end)
                    if i_el is None:
                        break
                    i_id, i_next = i_el
                    i_size_res = _read_ebml_size(audio_bytes, i_next, sub_end)
                    if i_size_res is None or i_size_res[0] is None:
                        break
                    i_size, i_payload = i_size_res
                    i_end = i_payload + i_size
                    if i_end > sub_end:
                        break
                    if i_id == _TIMESTAMP_SCALE_ID and 1 <= i_size <= 8:
                        scale = int.from_bytes(audio_bytes[i_payload:i_end], "big")
                        if scale > 0:
                            timestamp_scale_ns = scale
                    elif i_id == _DURATION_ID and i_size in (4, 8):
                        fmt = ">f" if i_size == 4 else ">d"
                        val = struct.unpack(fmt, audio_bytes[i_payload:i_end])[0]
                        if math.isfinite(val) and val > 0:
                            info_duration_ticks = float(val)
                    info_pos = i_end
                if info_duration_ticks is not None:
                    return info_duration_ticks * timestamp_scale_ns / 1_000_000_000.0
            elif sub_id == _CLUSTER_ID:
                cluster_ts: int | None = None
                c_pos = sub_payload
                while c_pos < sub_end:
                    c_el = _read_ebml_id(audio_bytes, c_pos, sub_end)
                    if c_el is None:
                        break
                    c_id, c_next = c_el
                    c_size_res = _read_ebml_size(audio_bytes, c_next, sub_end)
                    if c_size_res is None or c_size_res[0] is None:
                        break
                    c_size, c_payload = c_size_res
                    c_end = c_payload + c_size
                    if c_end > sub_end:
                        break
                    if c_id == _CLUSTER_TIMESTAMP_ID and 1 <= c_size <= 8:
                        cluster_ts = int.from_bytes(audio_bytes[c_payload:c_end], "big")
                        if max_cluster_tick is None or cluster_ts > max_cluster_tick:
                            max_cluster_tick = cluster_ts
                    elif c_id == _SIMPLE_BLOCK_ID and cluster_ts is not None:
                        rel_ts = _read_block_relative_timestamp(audio_bytes, c_payload, c_end)
                        if rel_ts is not None:
                            tick = cluster_ts + rel_ts
                            if max_cluster_tick is None or tick > max_cluster_tick:
                                max_cluster_tick = tick
                    elif c_id == _BLOCK_GROUP_ID and cluster_ts is not None:
                        bg_pos = c_payload
                        while bg_pos < c_end:
                            bg_el = _read_ebml_id(audio_bytes, bg_pos, c_end)
                            if bg_el is None:
                                break
                            bg_id, bg_next = bg_el
                            bg_size_res = _read_ebml_size(audio_bytes, bg_next, c_end)
                            if bg_size_res is None or bg_size_res[0] is None:
                                break
                            bg_size, bg_payload = bg_size_res
                            bg_end = bg_payload + bg_size
                            if bg_end > c_end:
                                break
                            if bg_id == _BLOCK_ID:
                                rel_ts = _read_block_relative_timestamp(
                                    audio_bytes, bg_payload, bg_end
                                )
                                if rel_ts is not None:
                                    tick = cluster_ts + rel_ts
                                    if max_cluster_tick is None or tick > max_cluster_tick:
                                        max_cluster_tick = tick
                            bg_pos = bg_end
                    c_pos = c_end
                if sub_size is None:
                    break
            elif sub_size is None:
                break

            seg_pos = sub_end
        break

    if info_duration_ticks is not None:
        return info_duration_ticks * timestamp_scale_ns / 1_000_000_000.0
    if max_cluster_tick is not None and max_cluster_tick > 0:
        return max_cluster_tick * timestamp_scale_ns / 1_000_000_000.0
    return None


def extract_audio_duration_seconds(audio_bytes: bytes, content_type: str) -> float | None:
    """Extract duration in seconds from validated audio bytes matching content_type."""
    extension = AUDIO_CONTENT_TYPE_EXTENSIONS.get(content_type)
    if extension is None:
        return None

    try:
        if extension == "wav":
            return _extract_wav_duration(audio_bytes)
        if extension == "flac":
            parsed = FLAC(io.BytesIO(audio_bytes))
            return float(parsed.info.length)
        if extension in {"mp3", "mpga"}:
            parsed = MP3(io.BytesIO(audio_bytes))
            return float(parsed.info.length)
        if extension in {"mp4", "m4a"}:
            parsed = MP4(io.BytesIO(audio_bytes))
            return float(parsed.info.length)
        if extension == "ogg":
            return _extract_ogg_duration(audio_bytes)
        if extension == "webm":
            return _extract_webm_duration(audio_bytes)
    except (MutagenError, AttributeError, ValueError, TypeError, OSError):
        return None

    return None


def validate_audio_upload(
    audio_bytes: bytes,
    content_type: str | None,
    *,
    max_bytes: int,
    max_seconds: int,
) -> tuple[str, float]:
    """Validate audio format, byte size, container readability, and max duration."""
    normalized_type = normalize_audio_content_type(content_type)
    if normalized_type not in AUDIO_CONTENT_TYPE_EXTENSIONS:
        raise UnsupportedAudioFormatError()

    if not audio_bytes:
        raise InvalidAudioError("Audio file must not be empty.")

    if len(audio_bytes) > max_bytes:
        raise AudioTooLargeError(max_bytes)

    duration_seconds = extract_audio_duration_seconds(audio_bytes, normalized_type)
    if duration_seconds is None or not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise InvalidAudioError(
            "Invalid or unreadable audio file; duration could not be verified."
        )

    if duration_seconds > max_seconds:
        raise AudioTooLongError(max_seconds)

    return normalized_type, duration_seconds
