"""Manual one-off Groq integration verification script.

WARNING: Running this script calls the live Groq API and may consume free-tier quota.
It is NEVER run as part of pytest and never prints GROQ_API_KEY or note content.
"""

import argparse
import io
from pathlib import Path
import sys
import wave

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.services.ai import (  # noqa: E402
    AIProviderError,
    get_stt_provider,
    get_summarizer_provider,
)

MIME_BY_EXTENSION = {
    ".flac": "audio/flac",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/m4a",
    ".mpga": "audio/mpga",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Manually verify Groq summarization and speech-to-text adapters."
    )
    parser.add_argument(
        "--audio-file",
        type=Path,
        default=None,
        help="Optional path to a local audio clip for STT verification (uses synthetic WAV if omitted).",
    )
    parser.add_argument(
        "--skip-stt",
        action="store_true",
        help="Skip speech-to-text verification.",
    )
    parser.add_argument(
        "--skip-summary",
        action="store_true",
        help="Skip summarization verification.",
    )
    return parser.parse_args()


def _synthetic_wav_bytes() -> bytes:
    """Create a tiny 1-second silent mono 16kHz PCM WAV entirely in memory."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)
    return buffer.getvalue()


def main() -> int:
    print("NOTE: This manual check calls the live Groq API and may consume free-tier quota.")
    args = parse_args()
    settings = get_settings()

    if not settings.groq_api_key:
        print("GROQ_API_KEY is not configured in environment or backend/.env.", file=sys.stderr)
        return 1

    if not args.skip_summary:
        sample_note = (
            "Discussed the VoiceNotes M4 release plan. Completed M3 CRUD endpoints "
            "and approved Groq Whisper for transcription and GPT-OSS for summaries."
        )
        try:
            summarizer = get_summarizer_provider(settings)
            summary_result = summarizer.summarize(sample_note)
            print(
                f"Summarization OK (model={summary_result.model}, "
                f"summary_chars={len(summary_result.summary)})"
            )
        except AIProviderError as exc:
            print(f"Summarization FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1

    if not args.skip_stt:
        if args.audio_file is not None:
            if not args.audio_file.is_file():
                print(f"Audio file not found: {args.audio_file}", file=sys.stderr)
                return 1
            content_type = MIME_BY_EXTENSION.get(args.audio_file.suffix.lower())
            if not content_type:
                print(
                    f"Unsupported audio file extension: {args.audio_file.suffix}",
                    file=sys.stderr,
                )
                return 1
            audio_bytes = args.audio_file.read_bytes()
        else:
            audio_bytes = _synthetic_wav_bytes()
            content_type = "audio/wav"

        try:
            stt = get_stt_provider(settings)
            stt_result = stt.transcribe(audio_bytes, content_type)
            print(
                f"STT OK (language={stt_result.language}, "
                f"duration_seconds={stt_result.duration_seconds}, "
                f"text_chars={len(stt_result.text)})"
            )
        except AIProviderError as exc:
            print(f"STT FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
