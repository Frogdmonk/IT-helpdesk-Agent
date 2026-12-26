import io
import struct
import wave
from types import SimpleNamespace

import pytest

from app.voice.normalize import normalize_transcript
from app.voice.stt import Transcriber
from app.voice.tts import Speaker, join_wavs, split_for_tts
from tests.fakes import rate_limited


@pytest.mark.parametrize(
    "spoken", ["E one oh two", "E 102", "e-1-0-2", "E, one, zero, two", "E one hundred and two"]
)
def test_spoken_id_is_written_out(spoken):
    assert normalize_transcript(f"How many days does {spoken} have?") == (
        "How many days does E102 have?"
    )


@pytest.mark.parametrize(
    "text",
    ["I need one or two days off", "Call me at 1 0 2", "The one two three rule", "E1022 is wrong"],
)
def test_other_speech_is_unchanged(text):
    assert normalize_transcript(text) == text


@pytest.mark.parametrize("text", ["Short. Answer.", "word " * 150, "x" * 450, "One. " * 90, ""])
def test_pieces_fit_the_limit_and_keep_every_word(text):
    pieces = split_for_tts(text)
    assert all(0 < len(piece) <= 200 for piece in pieces)
    assert "".join("".join(pieces).split()) == "".join(text.split())


def make_wav(frames: int, streaming_header: bool = False) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(24000)
        writer.writeframes(b"\x01\x02" * frames)
    data = bytearray(buffer.getvalue())
    if streaming_header:  # servers that stream do not know the length up front
        data[4:8] = data[40:44] = struct.pack("<I", 0xFFFFFFFF)
    return bytes(data)


@pytest.mark.parametrize("streaming", [False, True])
def test_joined_audio_is_one_valid_file(streaming):
    joined = join_wavs([make_wav(100, streaming), make_wav(50, streaming)])
    with wave.open(io.BytesIO(joined)) as reader:
        assert reader.getnframes() == 150


def speech_client(reply):
    async def create(**kwargs):
        if isinstance(reply, Exception):
            raise reply

        async def read():
            return reply

        return SimpleNamespace(read=read)

    return SimpleNamespace(audio=SimpleNamespace(speech=SimpleNamespace(create=create)))


async def test_speaker_returns_audio():
    speaker = Speaker(speech_client(make_wav(10)), "tts", "hannah")
    assert (await speaker.synthesize("Hello.")).startswith(b"RIFF")


@pytest.mark.parametrize("reply", [rate_limited(), OSError(), b"not a wav"])
async def test_speech_failure_falls_back_to_the_browser(reply):
    assert await Speaker(speech_client(reply), "tts", "hannah").synthesize("Hello.") is None


async def test_very_long_answer_uses_the_browser_voice():
    speaker = Speaker(speech_client(make_wav(10)), "tts", "hannah")
    assert await speaker.synthesize("word " * 400) is None


def stt_client(text):
    async def create(**kwargs):
        return SimpleNamespace(text=text)

    return SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))


@pytest.mark.parametrize("heard", [" Thank you.", " .", "", " Thanks for watching!"])
async def test_silence_is_not_treated_as_speech(heard):
    assert await Transcriber(stt_client(heard), "stt").transcribe(b"audio", "q.webm") == ""


@pytest.mark.parametrize(
    ("heard", "expected"),
    [
        (" Show leave for E one oh two.", "Show leave for E102."),
        (" Yes, please.", "Yes, please."),
        (" 102", "102"),
    ],
)
async def test_speech_is_transcribed_and_normalised(heard, expected):
    assert await Transcriber(stt_client(heard), "stt").transcribe(b"a", "q.webm") == expected


@pytest.mark.parametrize("text", ["E one hundred and twelve", "E one hundred twenty two"])
def test_id_that_is_not_understood_is_left_alone(text):
    assert normalize_transcript(text) == text
