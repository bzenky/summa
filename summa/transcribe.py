import tempfile
from pathlib import Path

from summa import youtube
from summa.progress import OnProgress, Progress, Step
from summa.youtube import Segment, Source, Transcript


def transcribe_audio(
    video_id: str, model_name: str, on_progress: OnProgress, cookies: Path | None = None
) -> Transcript:
    from faster_whisper import WhisperModel

    with tempfile.TemporaryDirectory(prefix="summa-") as tmp:
        on_progress(Progress(Step.DOWNLOADING_AUDIO))
        audio = youtube.download_audio(video_id, Path(tmp), cookies)
        on_progress(Progress(Step.LOADING_SPEECH_MODEL))
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        pieces, info = model.transcribe(str(audio), vad_filter=True)
        segments, shown = [], -1
        on_progress(Progress(Step.TRANSCRIBING))
        for piece in pieces:
            if piece.text.strip():
                segments.append(Segment(piece.start, piece.text.strip()))
            percent = int(100 * piece.end / info.duration) if info.duration else 0
            if percent != shown:
                shown = percent
                on_progress(Progress(Step.TRANSCRIBING, min(percent, 100), 100))
    if not segments:
        raise youtube.NoCaptions(video_id)
    return Transcript(Source.AUDIO, segments, info.language)
