import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import StrEnum


class Step(StrEnum):
    TRANSLATING = "translating"
    FETCHING_INFO = "fetching_info"
    FETCHING_CAPTIONS = "fetching_captions"
    DOWNLOADING_AUDIO = "downloading_audio"
    LOADING_SPEECH_MODEL = "loading_speech_model"
    TRANSCRIBING = "transcribing"
    SUMMARIZING = "summarizing"
    WRITING_SUMMARY = "writing_summary"


@dataclass(frozen=True)
class Progress:
    """The step a running job is on, for the web UI to word in the reader's language.

    `done` of `total` counts parts or percent within the step, when the step has them.
    """

    step: Step
    done: int | None = None
    total: int | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> "Progress":
        data = json.loads(raw)
        return cls(Step(data["step"]), data.get("done"), data.get("total"))


OnProgress = Callable[[Progress], None]
