import tempfile
from pathlib import Path
from collections.abc import Callable

from summa import youtube
from summa.youtube import Segment, Source, Transcript


def transcribe_audio(
    video_id: str, model_name: str, on_progress: Callable[[str], None], cookies: Path | None = None
) -> Transcript:
    from faster_whisper import WhisperModel

    with tempfile.TemporaryDirectory(prefix="summa-") as tmp:
        on_progress("Downloading audio")
        audio = youtube.download_audio(video_id, Path(tmp), cookies)
        on_progress("Loading speech model")
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        pieces, info = model.transcribe(str(audio), vad_filter=True)
        segments, shown = [], -1
        on_progress("Transcribing audio")
        for piece in pieces:
            if piece.text.strip():
                segments.append(Segment(piece.start, piece.text.strip()))
            percent = int(100 * piece.end / info.duration) if info.duration else 0
            if percent != shown:
                shown = percent
                on_progress(f"Transcribing audio {min(percent, 100)}%")
    if not segments:
        raise youtube.NoCaptions(video_id)
    return Transcript(Source.AUDIO, segments, info.language)
