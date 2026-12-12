import dataclasses
import json
import re

import httpx
import pytest

from summa.config import Length, Settings
from summa.progress import Progress, Step
from summa.summarize import (
    MAX_OUTPUT_TOKENS,
    OllamaState,
    OllamaUnavailable,
    Summary,
    SummaryError,
    Topic,
    ollama_state,
    render_blocks,
    summarize,
    translate,
)
from summa.youtube import Chapter, Segment, Source


def settings(num_ctx=16384):
    return Settings(db_path=None, ollama_url="http://ollama.test", model="m:1", num_ctx=num_ctx, language="English")


def reply(topics=None, summary=("First.", "Second.")):
    topics = topics if topics is not None else [{"title": "T", "explanation": "E", "start": "00:00"}]
    body = {"message": {"content": json.dumps({"topics": topics, "summary": list(summary)})}}
    return httpx.Response(200, json=body)


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_render_blocks_merges_into_30s_blocks():
    segs = [Segment(0, "a"), Segment(10, "b"), Segment(31, "c"), Segment(3700, "d")]
    assert render_blocks(segs) == ["[00:00] a b", "[00:31] c", "[1:01:40] d"]


def test_short_transcript_makes_one_call_and_parses():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return reply()

    result = summarize([Segment(0, "hello")], "Title", settings(), client_for(handler))
    assert len(seen) == 1
    assert seen[0]["stream"] is False
    assert seen[0]["options"]["num_ctx"] == 16384
    assert seen[0]["options"]["num_predict"] == MAX_OUTPUT_TOKENS
    assert seen[0]["format"]["required"] == ["topics", "summary"]
    assert "sponsor" in seen[0]["messages"][0]["content"]
    assert result.summary == "First.\n\nSecond."
    assert result.topics[0].title == "T"


def test_long_transcript_maps_then_reduces():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["messages"][-1]["content"])
        return reply()

    segs = [Segment(i * 40, "word " * 200) for i in range(20)]
    summarize(segs, "Title", settings(num_ctx=3000 + 1500), client_for(handler))
    reduce_calls = [c for c in calls if "consecutive parts of one video" in c]
    assert len(reduce_calls) == 1
    assert len(calls) - 1 > 1
    assert calls[-1] is reduce_calls[0]


def test_connection_error_raises_unavailable():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(OllamaUnavailable, match="Ollama not reachable at http://ollama.test"):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_slow_answer_fails_with_the_timeout():
    def handler(request):
        assert request.extensions["timeout"]["read"] == 600
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(SummaryError, match="did not answer within 600 s"):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_connect_timeout_still_means_unreachable():
    def handler(request):
        raise httpx.ConnectTimeout("timed out")

    with pytest.raises(OllamaUnavailable, match="not reachable"):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_answer_cut_off_at_the_output_limit_fails_clearly():
    def handler(request):
        cut = {
            "message": {"content": '{"topics": [{"title": "T"'},
            "done_reason": "length", "eval_count": MAX_OUTPUT_TOKENS,
        }
        return httpx.Response(200, json=cut)

    with pytest.raises(SummaryError, match=f"passed {MAX_OUTPUT_TOKENS} tokens"):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_requests_ask_ollama_to_fail_instead_of_dropping_text():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return reply()

    summarize([Segment(0, "x")], None, settings(), client_for(handler))
    assert (sent[0]["truncate"], sent[0]["shift"]) == (False, False)


# Ollama words this error differently depending on whether the request has a schema.
@pytest.mark.parametrize("error", [
    "request (9000 tokens) exceeds the available context size (8192 tokens), try increasing it",
    "the prompt is longer than the context length currently available to the model; shorten the "
    "prompt, adjust the context length in settings, or use a model with a longer context length",
])
def test_prompt_over_the_context_names_the_setting(error):
    def handler(request):
        return httpx.Response(400, json={"error": error})

    with pytest.raises(SummaryError, match=r"8192-token context\. Raise SUMMA_NUM_CTX"):
        summarize([Segment(0, "x")], None, settings(8192), client_for(handler))


def test_answer_that_fills_the_context_names_the_setting():
    def handler(request):
        cut = {
            "message": {"content": '{"topics": ['},
            "done_reason": "length", "prompt_eval_count": 8000, "eval_count": 192,
        }
        return httpx.Response(200, json=cut)

    with pytest.raises(SummaryError, match="filled the 8192-token context"):
        summarize([Segment(0, "x")], None, settings(8192), client_for(handler))


def test_missing_model_names_pull_command():
    def handler(request):
        return httpx.Response(404, json={"error": "model 'm:1' not found"})

    with pytest.raises(OllamaUnavailable, match="ollama pull m:1"):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_bad_json_raises_clear_error():
    def handler(request):
        return httpx.Response(200, json={"message": {"content": "not json"}})

    with pytest.raises(SummaryError):
        summarize([Segment(0, "x")], None, settings(), client_for(handler))


def test_summary_json_roundtrip():
    s = Summary([Topic("T", "E", "01:00"), Topic("U", "F", None)], "First.\n\nSecond.")
    assert Summary.from_json(s.to_json()) == s


def test_long_transcript_splits_even_when_context_is_large():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["messages"][-1]["content"])
        return reply()

    segs = [Segment(i * 40, "word " * 200) for i in range(20)]
    result = summarize(segs, "Title", settings(num_ctx=32768), client_for(handler))
    assert len(result.topics) == len(calls) - 1
    merges = [c for c in calls if "consecutive parts of one video" in c]
    assert len(calls) >= 3 and merges == [calls[-1]]
    assert "Part 1 (00:00 to " in calls[-1] and "Part 2 (" in calls[-1]


def test_progress_labels_for_single_pass():
    labels = []
    summarize([Segment(0, "hi")], None, settings(), client_for(lambda r: reply()), labels.append)
    assert labels == [Progress(Step.SUMMARIZING)]


def test_progress_labels_for_parts_then_writing():
    labels = []
    segs = [Segment(i * 40, "word " * 200) for i in range(20)]
    summarize(segs, "T", settings(num_ctx=3000 + 1500), client_for(lambda r: reply()), labels.append)
    n = len(labels) - 1
    assert n > 1
    assert labels == [Progress(Step.SUMMARIZING, i, n) for i in range(1, n + 1)] + [Progress(Step.WRITING_SUMMARY)]


@pytest.mark.parametrize(
    "language, expected",
    [
        ("Spanish", "Write everything in Spanish."),
        ("auto", "Write everything in the same language as the transcript."),
    ],
)
def test_system_prompt_names_the_language_or_follows_the_transcript(language, expected):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["messages"][0]["content"])
        return reply()

    cfg = dataclasses.replace(settings(), language=language)
    summarize([Segment(0, "hello")], "T", cfg, client_for(handler))
    assert seen[0].endswith(expected)
    assert ("Spanish" in seen[0]) == (language == "Spanish")


def test_topics_come_back_in_time_order():
    topics = [
        {"title": "Late", "explanation": "e", "start": "10:57"},
        {"title": "No stamp", "explanation": "e", "start": ""},
        {"title": "Early", "explanation": "e", "start": "09:24"},
        {"title": "Hour", "explanation": "e", "start": "1:00:05"},
    ]
    segs = [Segment(0, "a"), Segment(564, "b"), Segment(657, "c"), Segment(3605, "d")]

    result = summarize(segs, None, settings(), client_for(lambda r: reply(topics)))
    assert [t.title for t in result.topics] == ["No stamp", "Early", "Late", "Hour"]


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("01:30", "01:30"),  # exact block stamp is kept
        ("01:47", "01:30"),  # rounded time goes to the block that holds it, not the nearest
        ("02:00", "01:30"),
        ("9:59:59", "02:01"),  # past the end clamps to the last block
        ("01:38:17", "01:30"),  # past the end with an extra field reads as MM:SS
        ("soon", "00:00"),  # unreadable goes to the first block
        ("", "00:00"),
    ],
)
def test_topic_starts_snap_to_a_real_block(given, expected, caplog):
    segs = [Segment(0, "a"), Segment(90, "b"), Segment(121, "c")]
    topics = [{"title": "T", "explanation": "e", "start": given}]

    with caplog.at_level("WARNING", logger="summa.summarize"):
        result = summarize(segs, None, settings(), client_for(lambda r: reply(topics)))
    assert result.topics[0].start == expected
    assert ("Snapped 1 of 1" in caplog.text) == (given != expected)


def test_each_part_snaps_into_its_own_range():
    topics = [{"title": "T", "explanation": "e", "start": "00:00"}]
    segs = [Segment(i * 40, "word " * 200) for i in range(20)]
    result = summarize(segs, None, settings(num_ctx=4500), client_for(lambda r: reply(topics)))
    starts = [t.start for t in result.topics]
    assert len(starts) > 1
    assert starts[0] == "00:00"
    assert len(set(starts)) == len(starts)  # later parts clamp to their own first block


def test_summary_records_its_source_and_old_summaries_read_as_captions():
    s = Summary([], "s", "English", Source.AUDIO)
    assert Summary.from_json(s.to_json()) == s
    old = '{"topics": [], "summary": "s", "language": "English"}'
    assert Summary.from_json(old).source is Source.CAPTIONS


def tags(*names):
    return client_for(lambda r: httpx.Response(200, json={"models": [{"name": n} for n in names]}))


@pytest.mark.parametrize(
    ("model", "pulled", "expected"),
    [
        ("m:1", ["other:2", "m:1"], OllamaState.READY),
        ("m", ["m:latest"], OllamaState.READY),
        ("m:1", ["m:2"], OllamaState.MISSING),
        ("m:1", [], OllamaState.MISSING),
    ],
)
def test_ollama_state_checks_the_model_is_pulled(model, pulled, expected):
    s = dataclasses.replace(settings(), model=model)
    assert ollama_state(s, tags(*pulled)) == expected


def test_ollama_state_is_offline_when_unreachable_or_broken():
    def refuse(request):
        raise httpx.ConnectError("refused")

    assert ollama_state(settings(), client_for(refuse)) == OllamaState.OFFLINE
    assert ollama_state(settings(), client_for(lambda r: httpx.Response(500))) == OllamaState.OFFLINE
    assert ollama_state(settings(), client_for(lambda r: httpx.Response(200, text="<html>"))) == OllamaState.OFFLINE


def test_translate_keeps_timestamps_and_order_and_sets_the_language():
    original = Summary(
        [Topic("Olá", "Explicação", "00:10"), Topic("Fim", "Tchau", "02:00")],
        "Um.\n\nDois.", "Português (Brasil)", Source.AUDIO,
    )
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        topics = [{"title": "Hello", "explanation": "Explanation"}, {"title": "End", "explanation": "Bye"}]
        return reply(topics, summary=("One.", "Two."))

    result = translate(original, "English", settings(), client_for(handler))
    assert [(t.title, t.start) for t in result.topics] == [("Hello", "00:10"), ("End", "02:00")]
    assert (result.summary, result.language, result.source) == ("One.\n\nTwo.", "English", Source.AUDIO)
    schema = seen[0]["format"]["properties"]
    assert (schema["topics"]["minItems"], schema["topics"]["maxItems"]) == (2, 2)
    assert (schema["summary"]["minItems"], schema["summary"]["maxItems"]) == (2, 2)
    assert "English" in seen[0]["messages"][0]["content"]


def test_translate_fails_when_the_model_drops_a_topic():
    original = Summary([Topic("A", "a", "00:00"), Topic("B", "b", "00:30")], "S.")
    handler = lambda request: reply([{"title": "A", "explanation": "a"}], summary=("S.",))
    with pytest.raises(SummaryError):
        translate(original, "French", settings(), client_for(handler))


def test_saved_parts_are_reused_only_for_the_same_request():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["messages"][-1]["content"])
        return reply()

    segs = [Segment(i * 40, "word " * 200) for i in range(20)]
    saved = {}
    summarize(segs, "Title", settings(), client_for(handler), saved_parts=saved, on_part=saved.__setitem__)
    parts = len(calls) - 1
    assert len(saved) == parts > 1

    calls.clear()
    summarize(segs, "Title", settings(), client_for(handler), saved_parts=saved)
    assert len(calls) == 1 and "consecutive parts of one video" in calls[0]

    calls.clear()
    other = dataclasses.replace(settings(), language="Portuguese")
    summarize(segs, "Title", other, client_for(handler), saved_parts=saved)
    assert len(calls) == parts + 1


def test_answer_cites_moments_on_transcript_blocks_and_sends_the_question():
    from summa.summarize import answer

    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body["messages"][-1]["content"])
        reply = {"answer": [
            {"start": "[00:40]", "text": "He keeps the price."},
            {"start": "9:99:99", "text": "Then he adds seats."},
            {"start": "", "text": "Nothing on refunds."},
            {"start": "00:00", "text": " "},
        ]}
        return httpx.Response(200, json={"message": {"content": json.dumps(reply)}})

    segments = [Segment(0, "hello"), Segment(31, "price stays"), Segment(65, "seats")]
    text = answer("What about pricing?", segments, "T", settings(), client_for(handler))
    assert text == "[00:31] He keeps the price.\n\n[01:05] Then he adds seats.\n\nNothing on refunds."
    assert seen[0].endswith("Question: What about pricing?")
    assert "[00:31] price stays" in seen[0]


def ask_parts(part_reply, combined):
    """A handler for a transcript asked in parts: every part gets `part_reply` with its
    first block's timestamp, and the combine call gets `combined`."""
    calls = []

    def handler(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        calls.append(prompt)
        if "Notes from each part" in prompt:
            paragraphs = combined
        else:
            paragraphs = [(prompt.split("Transcript (timestamp in brackets):\n[")[1][:5], part_reply)]
        reply = {"answer": [{"start": s, "text": t} for s, t in paragraphs]}
        return httpx.Response(200, json={"message": {"content": json.dumps(reply)}})

    return handler, calls


# About 3 parts at a 4500-token context: 60 blocks of ~100 tokens each.
LONG = [Segment(i * 30, "word " * 80) for i in range(60)]


def test_long_transcript_is_asked_in_parts_then_combined():
    from summa.summarize import answer

    handler, calls = ask_parts("Part note.", combined=[("[00:30]", "Early."), ("29:31", "Late."), ("", " ")])
    text = answer("q?", LONG, "T", settings(num_ctx=4500), client_for(handler))
    parts, combine = calls[:-1], calls[-1]
    assert len(parts) >= 3 and all("one part of a longer video" in c for c in parts)
    assert all(c.endswith("Question: q?") for c in parts)
    assert "[00:00]" in parts[0] and "[00:00]" not in parts[-1]
    assert "[29:30]" in parts[-1] and "[29:30]" not in parts[0]
    assert "Question: q?" in combine and "[00:00] Part note." in combine
    assert combine.count("Part note.") == len(parts)
    assert text == "[00:30] Early.\n\n[29:30] Late."


def part_starts(segs, chapters):
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["messages"][-1]["content"])
        return reply()

    summarize(segs, "T", settings(num_ctx=32768), client_for(handler), chapters=chapters)
    return re.findall(r"one part of a longer video, from (\S+) to", "\n".join(calls))


def test_parts_end_only_where_a_chapter_ends():
    segs = [Segment(i * 30, "word " * 100) for i in range(40)]
    chapters = [Chapter(s, f"c{s}") for s in (0, 95, 400, 610, 790, 1000)]
    starts = part_starts(segs, chapters)
    assert len(starts) == len(part_starts(segs, [])) > 1
    # A part starts at the first segment of a chapter, never inside one.
    assert set(starts) <= {"00:00", "02:00", "07:00", "10:30", "13:30", "17:00"}
    assert part_starts(segs, []) != starts


def test_a_chapter_longer_than_a_part_is_cut_inside_without_adding_parts():
    segs = [Segment(i * 30, "word " * 100) for i in range(40)]
    assert len(part_starts(segs, [Chapter(0, "Everything")])) == len(part_starts(segs, []))


def test_a_cut_stays_inside_a_chapter_when_the_boundary_would_overfill_a_part():
    segs = [Segment(i * 30, "word " * 100) for i in range(26)]
    # Two parts; the only boundary, at 1:00, would leave the second part over budget.
    starts = part_starts(segs, [Chapter(0, "a"), Chapter(60, "b")])
    assert len(starts) == len(part_starts(segs, [])) == 2
    assert starts[1] != "01:00"


def test_chapters_leave_a_short_video_in_one_call():
    calls = []

    def handler(request):
        calls.append(request)
        return reply()

    segs = [Segment(0, "hi"), Segment(200, "there")]
    summarize(segs, "T", settings(), client_for(handler), chapters=[Chapter(0, "a"), Chapter(100, "b")])
    assert len(calls) == 1


def test_a_seed_is_sent_only_when_set():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return reply()

    summarize([Segment(0, "hi")], None, settings(), client_for(handler))
    summarize([Segment(0, "hi")], None, dataclasses.replace(settings(), seed=7), client_for(handler))
    assert "seed" not in bodies[0]["options"] and bodies[1]["options"]["seed"] == 7


def bodies_for(segs, length):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return reply()

    summarize(segs, "T", dataclasses.replace(settings(), length=length), client_for(handler))
    return seen


@pytest.mark.parametrize(
    "length, topics, paragraphs, explanation",
    [
        (Length.SHORT, 5, (1, 1), "a one-line explanation"),
        (Length.STANDARD, 12, (2, 4), "a one-line explanation"),
        (Length.DETAILED, 18, (4, 6), "two or three sentences"),
    ],
)
def test_length_sets_the_topics_paragraphs_and_explanations_asked_for(length, topics, paragraphs, explanation):
    [body] = bodies_for([Segment(0, "hello")], length)
    props = body["format"]["properties"]
    assert props["topics"]["maxItems"] == topics
    assert (props["summary"]["minItems"], props["summary"]["maxItems"]) == paragraphs
    assert explanation in body["messages"][0]["content"]


@pytest.mark.parametrize(
    "length, part_topics, part_paragraphs, merge_paragraphs",
    [(Length.SHORT, 1, 1, (1, 1)), (Length.STANDARD, 2, 1, (2, 4)), (Length.DETAILED, 3, 2, (4, 6))],
)
def test_length_shapes_each_part_and_the_combined_summary(length, part_topics, part_paragraphs, merge_paragraphs):
    segs = [Segment(i * 30, "word " * 120) for i in range(120)]
    *parts, merge = bodies_for(segs, length)
    assert len(parts) > 6
    for body in parts:
        props = body["format"]["properties"]
        assert props["topics"]["maxItems"] == part_topics
        assert props["summary"]["minItems"] == props["summary"]["maxItems"] == part_paragraphs
    summary = merge["format"]["properties"]["summary"]
    assert (summary["minItems"], summary["maxItems"]) == merge_paragraphs


def test_summary_records_its_length_and_old_summaries_read_as_standard():
    detailed = Summary([], "s", length=Length.DETAILED)
    assert Summary.from_json(detailed.to_json()).length is Length.DETAILED
    assert Summary.from_json('{"topics": [], "summary": "s"}').length is Length.STANDARD


def test_brackets_around_a_right_timestamp_are_removed_but_not_counted_as_a_snap():
    segs = [Segment(0, "a"), Segment(90, "b")]
    topics = [{"title": "T", "explanation": "e", "start": "[01:30]"}, {"title": "U", "explanation": "e", "start": "01:47"}]
    snaps = []
    result = summarize(segs, None, settings(), client_for(lambda r: reply(topics)), on_snap=snaps.append)
    assert [t.start for t in result.topics] == ["01:30", "01:30"]
    assert snaps == [1]
