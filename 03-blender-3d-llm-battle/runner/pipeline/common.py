import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from contextlib import contextmanager
from decimal import Decimal, ROUND_CEILING
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REMOTION_PUBLIC = ROOT / "remotion" / "public"
DESK_SOUND_CONFIG = ROOT / "remotion" / "src" / "audio-config.json"
LEGACY_DESK_SFX = ("sfx/pop.wav", "sfx/whoosh.wav", "sfx/stamp.wav")
MUSIC_BED = "music/bed.mp3"
SMOKE = ROOT / "episodes" / "_smoke_test"
FPS = 30
SAMPLE_RATE = 48_000


class PipelineError(Exception):
    pass


def read_json(path):
    def unique_keys(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise PipelineError(f"{path.name}: повтор JSON-ключа {key}.")
            data[key] = value
        return data

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / path.name
        pending.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        pending.replace(path)


def uses_music_bed(timeline):
    return timeline["profile"] == "episode" and "music" not in timeline and not timeline.get("musicTracks")


def shared_audio_assets(timeline):
    foley = tuple(cue["src"] for cue in read_json(DESK_SOUND_CONFIG).values())
    return foley + ((MUSIC_BED,) if uses_music_bed(timeline) else ())


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def data_hash(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def local_asset(episode, relative):
    path = episode / relative
    resolved = path.resolve()
    if not resolved.is_relative_to(episode.resolve()):
        raise PipelineError(f"Путь выходит за пределы выпуска: {relative}")
    return path


def has_file(path):
    return path.is_file() and path.stat().st_size > 0


@contextmanager
def episode_lock(episode):
    """The OS releases this lock when the process exits, including after a crash."""
    with (episode / ".production.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def run_media(*args, timeout=900):
    result = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode:
        detail = result.stderr.strip()[-3000:]
        raise PipelineError(f"{args[0]} завершился с кодом {result.returncode}: {detail}")
    return result


def wav_frames(path):
    result = run_media(
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_streams", "-of", "json", str(path),
    )
    streams = json.loads(result.stdout)["streams"]
    if not streams:
        raise PipelineError(f"Нет звукового потока: {path}")
    stream = streams[0]
    if (stream.get("codec_name"), stream.get("sample_rate"), stream.get("channels")) != (
        "pcm_s16le", str(SAMPLE_RATE), 1,
    ):
        raise PipelineError(f"Ожидается mono PCM s16le {SAMPLE_RATE} Гц: {path}")
    numerator, denominator = map(int, stream["time_base"].split("/"))
    frames = Decimal(stream["duration_ts"]) * numerator * FPS / denominator
    if not frames.is_finite() or frames <= 0:
        raise PipelineError(f"Некорректная длительность аудио: {path}")
    return int(frames.to_integral_value(rounding=ROUND_CEILING))


def assert_profile(episode, timeline):
    if (timeline["profile"] == "smoke") != (episode.resolve() == SMOKE):
        raise PipelineError("Профиль smoke доступен только в episodes/_smoke_test.")


def pronunciation_map(episode):
    mapping = read_json(episode / "pronunciation_map.json")
    if not isinstance(mapping, dict) or any(
        not key.strip() or not isinstance(value, str) or not value.strip() for key, value in mapping.items()
    ):
        raise PipelineError("pronunciation_map.json должен содержать пары непустых строк.")
    if len({key.lower() for key in mapping}) != len(mapping):
        raise PipelineError("В pronunciation_map.json есть ключи, различающиеся только регистром.")
    return mapping


def spoken_text(text, mapping):
    if not mapping:
        return text.strip()
    by_lower = {key.lower(): value for key, value in mapping.items()}
    terms = sorted(mapping, key=len, reverse=True)
    # Nonspacing marks in the input belong to words for pronunciation matching.
    marks = "".join(sorted({char for char in text if unicodedata.category(char) == "Mn"}))
    word_char = rf"[\w{re.escape(marks)}]"
    alternatives = "|".join(map(re.escape, terms))
    pattern = rf"(?<!{word_char})(?:{alternatives})(?!{word_char})"
    return re.sub(pattern, lambda match: by_lower.get(match[0].lower(), match[0]), text, flags=re.IGNORECASE).strip()


def audio_identity(beat, mapping, mode):
    return {
        "kind": mode,
        "input": spoken_text(beat["tts_text"], mapping) if mode == "live" else "",
        "plannedFrames": beat["plannedFrames"] if mode != "live" else None,
    }


def read_audio_record(episode, beat, mapping, *, live_only):
    path = local_asset(episode, beat["audio"])
    record = read_json(episode / "audio" / ".cache" / f"{beat['id']}.json")
    kind = record["identity"]["kind"]
    allowed = {"divider"} if beat["scene"] == "ChapterDivider" else {"live"} if live_only else {"live", "dry"}
    if kind not in allowed or record["identity"] != audio_identity(beat, mapping, kind):
        raise PipelineError(f"{beat['id']}: озвучка устарела или имеет неподходящий режим ({kind}).")
    if not has_file(path) or file_hash(path) != record["wavSha256"]:
        raise PipelineError(f"{beat['id']}: аудио не соответствует записи генерации.")
    return record


def require_finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise PipelineError("JSON содержит недопустимое числовое значение.")
    if isinstance(value, dict):
        for item in value.values():
            require_finite(item)
    if isinstance(value, list):
        for item in value:
            require_finite(item)


def cli(main):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        return main() or 0
    except (PipelineError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
