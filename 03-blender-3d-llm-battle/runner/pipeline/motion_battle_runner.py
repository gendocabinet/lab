import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import dotenv_values

from common import ROOT, PipelineError, atomic_json, cli, file_hash, read_json, run_media


OPENROUTER = "https://openrouter.ai/api/v1"
BENCHMARK_KEY = "OPENROUTER_BENCHMARK_API_KEY"
REMOTION = ROOT / "remotion"
TSC = REMOTION / "node_modules" / "typescript" / "bin" / "tsc"
REMOTION_CLI = REMOTION / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
QA_FRAMES = (60, 150, 240)
QA_FILES = tuple(f"frame_{frame:03}.png" for frame in QA_FRAMES)
BUILD_FILES = ("compile_log.txt", "render_log.txt", "submission.mp4", "contact_sheet.png", *QA_FILES)
GENERATION_FILES = ("raw_response.md", "api_response.json", "Submission.tsx")
FENCE = re.compile(
    r"^[ \t]{0,3}(?P<fence>`{3,}|~{3,})[ \t]*(?P<language>[^\s`~]*)[^\r\n]*\r?\n"
    r"(?P<code>.*?)^[ \t]{0,3}(?P=fence)[`~]*[ \t]*\r?$",
    re.MULTILINE | re.DOTALL,
)
EXPORT = re.compile(
    r"\bexport\s+(?:default\b|(?:async\s+)?(?:const|let|var|function|class)\s+BattleVideo\b)"
    r"|\bexport\s*\{[^}]*\b(?:BattleVideo|default)\b[^}]*\}"
)
REACT_COMPONENT = re.compile(
    r"<>|</[\w.]|<[a-zA-Z][\w.:-]*(?:\s+[^<>]*)?\s*/>|\bcreateElement\s*\("
    r"|\b(?:FC|FunctionComponent|ComponentType|JSX\.Element)\b|(?:\breturn|=>)\s+null\b"
)

MOCK_SUBMISSIONS = {
    "mock-valid": """Вот компонент:
```tsx
import {AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

export default function BattleVideo() {
  const frame = useCurrentFrame();
  const {durationInFrames, width} = useVideoConfig();
  const x = interpolate(frame, [0, Math.max(1, durationInFrames - 1)], [0, width * 0.65]);
  return (
    <AbsoluteFill style={{backgroundColor: '#111827', justifyContent: 'center'}}>
      <div style={{marginLeft: '10%', transform: `translateX(${x}px)`, width: '15%',
        aspectRatio: '1', borderRadius: '50%', backgroundColor: '#38bdf8'}} />
    </AbsoluteFill>
  );
}
```
""",
    "mock-broken": """import {AbsoluteFill} from 'remotion';

export const BattleVideo = () => {
  const count: number = 'intentional TypeScript error';
  return <AbsoluteFill>{count}</AbsoluteFill>;
};
""",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def openrouter_request(path, *, key=None, payload=None, timeout=None):
    headers = {"Accept": "application/json", "X-Title": "YouTube-RU Motion Battle"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    request = Request(OPENROUTER + path, data=body, headers=headers)
    if timeout is None:
        timeout = 360 if body is not None else 20
    status = None
    try:
        try:
            response = build_opener(NoRedirect()).open(request, timeout=timeout)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            data = response.read().decode("utf-8", errors="replace")
    except (OSError, HTTPException) as error:
        detail = str(error)
        return status, {"transport_error": detail.replace(key, "[redacted]") if key else detail}

    if key:
        # A provider error can echo request data. Persist response bodies only.
        data = data.replace(key, "[redacted]")
    try:
        return status, json.loads(data)
    except ValueError:
        return status, {"unparsed_body": data}


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_decimal(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


def display_number(value):
    if value is None:
        return "—"
    return format(value, "f") if isinstance(value, Decimal) else str(value)


def closest_models(model_id, available):
    target = model_id.lower()
    parts = re.findall(r"[a-z0-9]+", target.rsplit("/", 1)[-1])
    matches = [
        candidate for candidate in available
        if target in candidate.lower() or candidate.lower() in target
        or any(len(part) >= 3 and part in candidate.lower() for part in parts)
    ]
    return sorted(matches, key=lambda candidate: (-SequenceMatcher(None, target, candidate.lower()).ratio(), candidate))[:5]


def check_models(models):
    status, response = openrouter_request("/models")
    data = as_dict(response).get("data")
    if status != 200 or not isinstance(data, list):
        raise PipelineError(f"GET /models: {api_error(status, response)}")
    available = {model["id"]: model for model in data if isinstance(model, dict) and isinstance(model.get("id"), str)}
    rows = [("slug", "id", "name", "$/1M in", "$/1M out", "context_length", "supported")]
    missing = []
    for slug, model_id in models:
        model = available.get(model_id)
        if model is None:
            missing.append(model_id)
            continue
        prices = as_dict(model.get("pricing"))
        per_million = []
        for field in ("prompt", "completion"):
            price = as_decimal(prices.get(field))
            per_million.append(display_number(price * 1_000_000 if price is not None else None))
        parameters = model.get("supported_parameters")
        supported = ", ".join(
            f"{name}={'yes' if name in parameters else 'no'}" for name in ("reasoning", "temperature")
        ) if isinstance(parameters, list) else "unknown"
        rows.append((slug, model_id, display_number(model.get("name")), *per_million,
                     display_number(model.get("context_length")), supported))
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        print("  ".join(value.ljust(width) for value, width in zip(row, widths)).rstrip())
    for model_id in missing:
        suggestions = ", ".join(closest_models(model_id, available)) or "нет совпадений по подстроке"
        print(f"Модель {model_id} отсутствует. Ближайшие совпадения: {suggestions}")
    return int(bool(missing))


def api_error(status, response):
    data = as_dict(response)
    error = data.get("error")
    detail = as_dict(error).get("message") or error or data.get("transport_error") or data.get("unparsed_body")
    label = f"HTTP {status}" if status is not None else "нет HTTP-ответа"
    return f"{label}: {str(detail).strip()[:500]}" if detail else label


def generation_billing(generation_id, key):
    attempts = []
    for _ in range(2):
        time.sleep(1)
        status, response = openrouter_request(f"/generation?{urlencode({'id': generation_id})}", key=key)
        attempts.append({"http_status": status, "response": response})
        data = as_dict(as_dict(response).get("data"))
        cost = as_decimal(data.get("total_cost"))
        if status == 200 and cost is not None:
            return cost, attempts
    return None, attempts


def extract_tsx(raw):
    fences = list(FENCE.finditer(raw))
    candidates = [match["code"] for match in fences if match["language"].lower() in ("", "tsx", "typescript", "jsx")]
    if not fences:
        candidates = [raw.lstrip("\ufeff")]
    components = [code.strip() for code in candidates if EXPORT.search(code) and REACT_COMPONENT.search(code)]
    if not components:
        raise PipelineError("В ответе отсутствует TSX-компонент с экспортом BattleVideo или default.")
    return max(components, key=len) + "\n"


def new_result(slug, model_id, prompt_hash=None, system_hash=None):
    return {
        "slug": slug, "model_id": model_id, "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "prompt_sha256": prompt_hash, "system_sha256": system_hash, "generation_id": None,
        "http_status": None, "latency_sec": None, "usage": {}, "cost_usd": None,
        "usage_cost_usd": None, "generation_total_cost_usd": None, "cost_source": None,
        "error_summary": None,
    }


def reset_build(result, options):
    result.update(
        compile_ok=False, render_ok=False, qa_ok=False, mp4_sha256=None, mp4_bytes=None,
        mp4_path=None, contact_sheet_path=None, qa_frames={}, render_settings=options,
    )


def generate(folder, result, args, messages, key):
    result.update(temperature=args.temperature, reasoning_effort=args.reasoning_effort, max_tokens=args.max_tokens)
    generation_attempts = []
    if args.dry_run:
        raw = MOCK_SUBMISSIONS[result["slug"]]
        response = {"mock": True, "choices": [{"message": {"content": raw}}]}
        result.update(cost_usd=0, cost_source="mock")
        cost = Decimal(0)
    else:
        payload = {
            "model": result["model_id"], "messages": messages, "stream": False,
            "usage": {"include": True}, "max_tokens": args.max_tokens,
            "provider": {"require_parameters": True, "allow_fallbacks": False},
        }
        if args.temperature is not None:
            payload["temperature"] = args.temperature
        if args.reasoning_effort != "none":
            payload["reasoning"] = {"effort": args.reasoning_effort}
        started = time.monotonic()
        status, response = openrouter_request("/chat/completions", key=key, payload=payload, timeout=args.timeout)
        result.update(http_status=status, latency_sec=round(time.monotonic() - started, 3))
        data = as_dict(response)
        generation_id = data.get("id")
        if not isinstance(generation_id, str) or not generation_id:
            generation_id = None
        usage = as_dict(data.get("usage"))
        reasoning = usage.get("reasoning_tokens")
        if reasoning is None:
            reasoning = as_dict(usage.get("completion_tokens_details")).get("reasoning_tokens")
        usage_cost = as_decimal(usage.get("cost"))
        generation_cost, generation_attempts = generation_billing(generation_id, key) if generation_id else (None, [])
        cost, cost_source = usage_cost, "usage" if usage_cost is not None else None
        if generation_cost is not None:
            cost, cost_source = generation_cost, "generation"
        elif cost is None and not generation_id and status in (400, 401, 402, 403, 404, 422, 429):
            cost, cost_source = Decimal(0), "rejected"
        result.update(
            generation_id=generation_id,
            usage={**{field: usage.get(field) for field in ("prompt_tokens", "completion_tokens", "total_tokens", "cost")},
                   "reasoning_tokens": reasoning},
            usage_cost_usd=float(usage_cost) if usage_cost is not None else None,
            generation_total_cost_usd=float(generation_cost) if generation_cost is not None else None,
            cost_usd=float(cost) if cost is not None else None, cost_source=cost_source,
        )
        choices = data.get("choices")
        choice = as_dict(choices[0]) if isinstance(choices, list) and choices else {}
        raw = as_dict(choice.get("message")).get("content")
        if not isinstance(raw, str):
            raw = ""
        if status != 200 or data.get("error") or choice.get("error"):
            result["error_summary"] = api_error(status, {**data, "error": data.get("error") or choice.get("error")})
        elif not raw.strip():
            result["error_summary"] = f"OpenRouter вернул пустой текст (finish_reason={choice.get('finish_reason')})."

    atomic_json(folder / "api_response.json", {"chat_completion": response, "generation_attempts": generation_attempts})
    (folder / "raw_response.md").write_bytes(raw.encode("utf-8"))
    if result["error_summary"] is None:
        try:
            code = extract_tsx(raw)
            (folder / "Submission.tsx").write_text(code, encoding="utf-8", newline="\n")
        except PipelineError as error:
            result["error_summary"] = str(error)
    return cost


@contextmanager
def battle_workspace():
    source = (REMOTION / "src").resolve()
    battle = source / "_battle_tmp"
    if battle.resolve() != battle:
        raise PipelineError(f"Ожидался обычный каталог: {battle}")
    battle.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="run-", dir=battle) as work:
            path = Path(work).resolve()
            if path.parent != battle:
                raise PipelineError(f"Временный каталог вышел за пределы {battle}.")
            yield path
    finally:
        try:
            battle.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            if not any(battle.iterdir()):
                raise


def stage_submission(work, submission, settings):
    work.mkdir()
    shutil.copyfile(submission, work / "Submission.tsx")
    entry = work / "entry.tsx"
    entry.write_text(f"""import type {{ComponentType}} from 'react';
import {{Composition, registerRoot}} from 'remotion';
import * as submission from './Submission';

const {{BattleVideo, default: DefaultSubmission}}: {{BattleVideo?: ComponentType; default?: ComponentType}} = submission;
const BattleEntry = BattleVideo ?? DefaultSubmission;
if (!BattleEntry) {{
  throw new Error('Submission must export BattleVideo or a default component.');
}}

const Root = () => (
  <Composition id="BattleEntry" component={{BattleEntry}} durationInFrames={{{settings['duration_frames']}}}
    fps={{{settings['fps']}}} width={{{settings['width']}}} height={{{settings['height']}}} />
);

registerRoot(Root);
""", encoding="utf-8")
    config = work / "tsconfig.battle.json"
    atomic_json(config, {"extends": "../../../../tsconfig.json", "include": ["entry.tsx", "Submission.tsx"]})
    return entry, config


def logged_command(command, log, env, timeout):
    with log.open("wb") as handle:
        try:
            process = subprocess.run(command, cwd=REMOTION, env=env, stdout=handle, stderr=subprocess.STDOUT,
                                     timeout=timeout)
            return process.returncode
        except (OSError, subprocess.SubprocessError) as error:
            handle.write(f"\n{error}\n".encode("utf-8", errors="replace"))
            raise PipelineError(f"Сбой запуска {command[1]} ({log.name}): {error}") from error


def qa_images(video, output, settings):
    duration, fps = settings["duration_frames"], settings["fps"]
    sheet_filter = f"fps={10 * fps}/{duration},scale=384:-1,setsar=1,tile=5x2"
    run_media("ffmpeg", "-v", "error", "-i", str(video), "-vf", sheet_filter,
              "-frames:v", "1", str(output / "contact_sheet.png"))
    source_frames = QA_FRAMES if duration > QA_FRAMES[-1] else tuple(duration * frame // 300 for frame in QA_FRAMES)
    for name, frame in zip(QA_FILES, source_frames):
        run_media("ffmpeg", "-v", "error", "-i", str(video), "-vf", f"select=eq(n\\,{frame})",
                  "-frames:v", "1", str(output / name))
    for name in ("contact_sheet.png", *QA_FILES):
        if not (output / name).is_file():
            raise PipelineError(f"FFmpeg не создал {name}.")
    return dict(zip(QA_FILES, source_frames))


def build_submission(folder, run_dir, result, child_env):
    submission = folder / "Submission.tsx"
    if not submission.is_file():
        result["error_summary"] = "Файл Submission.tsx отсутствует."
        return

    try:
        settings = result["render_settings"]
        entry, config = stage_submission(run_dir / result["slug"], submission, settings)
        compile_status = logged_command(
            ["node", str(TSC), "--project", str(config), "--noEmit", "--pretty", "false"],
            folder / "compile_log.txt", child_env, timeout=120,
        )
        if compile_status:
            result["error_summary"] = f"TypeScript завершился с кодом {compile_status}. См. compile_log.txt."
            return
        result["compile_ok"] = True

        with tempfile.TemporaryDirectory(prefix=".media-", dir=folder) as pending:
            output = Path(pending)
            video = output / "submission.mp4"
            public = output / "public"
            public.mkdir()
            render_status = logged_command(
                ["node", str(REMOTION_CLI), "render", entry.relative_to(REMOTION).as_posix(), "BattleEntry",
                 str(video), "--codec=h264", "--concurrency=4", f"--public-dir={public}"],
                folder / "render_log.txt", child_env, timeout=900,
            )
            if render_status or not video.is_file() or video.stat().st_size == 0:
                result["error_summary"] = f"Remotion не создал MP4 (код {render_status}). См. render_log.txt."
                return
            mp4_hash, mp4_size = file_hash(video), video.stat().st_size
            video_target = folder / video.name
            video.replace(video_target)
            result.update(render_ok=True, mp4_sha256=mp4_hash, mp4_bytes=mp4_size,
                          mp4_path=video_target.relative_to(folder.parent).as_posix())
            result["qa_frames"] = qa_images(video_target, output, settings)
            for name in ("contact_sheet.png", *QA_FILES):
                (output / name).replace(folder / name)
            result.update(qa_ok=True, contact_sheet_path=f"{folder.name}/contact_sheet.png")
    except (PipelineError, OSError, subprocess.SubprocessError) as error:
        result["error_summary"] = str(error)


def markdown_cell(value):
    return display_number(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def write_summary(out_dir, mode, args, results, spent, requests, stop_reason):
    summary = {
        "mode": mode, "max_usd": float(args.max_usd), "spent_usd": float(spent), "chat_requests": requests,
        "stop_reason": stop_reason, "models": results,
        "reasoning_effort": args.reasoning_effort if mode != "render-only" else None,
    }
    atomic_json(out_dir / "summary.json", summary)
    lines = [
        "# YouTube-RU Motion Battle", "", f"Режим: `{mode}`. Запросов chat/completions: {requests}. "
        f"Учтено за этот запуск: ${spent:f}.", "",
    ]
    if stop_reason:
        lines.extend((stop_reason, ""))
    lines.extend((
        "| Slug | Model ID | TSC | Render | QA | Latency, s | In | Out | Reasoning | Cost, $ | MP4 | Contact sheet | Error |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ))
    for result in results:
        usage = result["usage"]
        cells = (
            result["slug"], result["model_id"], *["OK" if result[field] else "—" if result.get("skipped") else "FAIL"
                                                 for field in ("compile_ok", "render_ok", "qa_ok")],
            result["latency_sec"], usage.get("prompt_tokens"), usage.get("completion_tokens"),
            usage.get("reasoning_tokens"), result["cost_usd"], result["mp4_path"], result["contact_sheet_path"],
            result["error_summary"],
        )
        lines.append("| " + " | ".join(map(markdown_cell, cells)) + " |")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def text_and_hash(path):
    if path is None:
        return None, None
    data = path.read_bytes()
    return data.decode("utf-8-sig"), hashlib.sha256(data).hexdigest()


@contextmanager
def output_lock(out_dir):
    lock = out_dir / ".motion-battle.lock"
    try:
        lock.mkdir()
    except FileExistsError as error:
        raise PipelineError(f"Каталог вывода занят другим прогоном: {out_dir}") from error
    try:
        yield
    finally:
        lock.rmdir()


def run_battle(args, models):
    out_dir = args.out_dir.resolve()
    mode = "dry-run" if args.dry_run else "render-only" if args.render_only else "live"
    settings = {"duration_frames": args.duration_frames or (60 if args.dry_run else 300),
                "fps": args.fps, "width": args.width, "height": args.height}
    key = None
    if args.dry_run:
        models = [(slug, f"mock/{slug}") for slug in MOCK_SUBMISSIONS]
    elif args.render_only:
        if not models and out_dir.is_dir():
            models = [(folder.name, None) for folder in sorted(out_dir.iterdir())
                      if folder.is_dir() and (folder / "Submission.tsx").is_file()]
        if not models:
            raise PipelineError(f"В {out_dir} нет сохранённых Submission.tsx.")
    else:
        if args.env_key.upper() == "OPENROUTER_API_KEY":
            raise PipelineError("Укажите отдельный ключ для бенчмарка. OPENROUTER_API_KEY используется для TTS.")
        config = {**dotenv_values(ROOT / ".env"), **os.environ}
        key = (config.get(args.env_key) or "").strip()
        if not key:
            raise PipelineError(f"Укажите {args.env_key} в окружении или .env.")

    if not TSC.is_file() or not REMOTION_CLI.is_file():
        raise PipelineError("Установите зависимости командой npm ci из каталога remotion.")
    for binary in ("node", "ffmpeg"):
        if not shutil.which(binary):
            raise PipelineError(f"Исполняемый файл {binary} отсутствует в PATH.")

    prompt, prompt_hash = text_and_hash(args.prompt_file if not args.render_only else None)
    system, system_hash = text_and_hash(args.system_file if not args.render_only else None)
    if mode == "live" and not prompt.strip():
        raise PipelineError("Файл --prompt-file пуст.")
    messages = ([{"role": "system", "content": system}] if system is not None else []) + [{"role": "user", "content": prompt}]
    private_keys = {args.env_key.upper(), BENCHMARK_KEY, "OPENROUTER_API_KEY"}
    child_env = {name: value for name, value in os.environ.items() if name.upper() not in private_keys}
    out_dir.mkdir(parents=True, exist_ok=True)
    stop_reason = None
    spent, requests, results = Decimal(0), 0, []

    with output_lock(out_dir), battle_workspace() as run_dir:
        for slug, model_id in models:
            folder = out_dir / slug
            if not valid_slug(slug) or folder.resolve() != folder:
                raise PipelineError(f"Недопустимый каталог модели: {folder}")
            record = folder / "result.json"
            result = new_result(slug, model_id, prompt_hash, system_hash)
            if args.render_only and record.is_file():
                previous = read_json(record)
                saved_model = previous.get("model_id")
                if saved_model and model_id and saved_model != model_id:
                    raise PipelineError(f"{slug}: в {record.name} указан model_id {saved_model}, получен {model_id}.")
                result.update(previous, slug=slug, model_id=saved_model or model_id, error_summary=None, skipped=False,
                              rerendered_at_utc=datetime.now(timezone.utc).isoformat())
            reset_build(result, settings)

            if mode == "live" and spent >= args.max_usd and stop_reason is None:
                stop_reason = f"Достигнут лимит ${args.max_usd:f}. Учтённые расходы: ${spent:f}."
            if stop_reason:
                result.update(skipped=True, error_summary=stop_reason)
                if not record.exists():
                    atomic_json(record, result)
            else:
                folder.mkdir(exist_ok=True)
                artifacts = BUILD_FILES if args.render_only else (*BUILD_FILES, *GENERATION_FILES)
                for name in artifacts:
                    (folder / name).unlink(missing_ok=True)

                print(f"{slug} ({model_id or result['model_id'] or mode})", flush=True)
                if not args.render_only:
                    requests += int(mode == "live")
                    cost = generate(folder, result, args, messages, key)
                    if cost is None:
                        stop_reason = f"Стоимость {slug} не подтверждена. Следующие платные запросы остановлены."
                    else:
                        spent += cost
                    atomic_json(record, result)

                if result["error_summary"] is None:
                    build_submission(folder, run_dir, result, child_env)
                atomic_json(record, result)
                print(result["error_summary"] or f"{slug}: MP4 и контрольные кадры готовы.", flush=True)
            results.append(result)
            write_summary(out_dir, mode, args, results, spent, requests, stop_reason)

    print(out_dir / "summary.md")
    if args.dry_run:
        valid, broken = results
        return int(not (valid["qa_ok"] and not broken["compile_ok"]
                        and "TS2322" in (out_dir / broken["slug"] / "compile_log.txt").read_text(encoding="utf-8")))
    return int(any(not item["qa_ok"] for item in results))


def valid_slug(slug):
    return re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", slug) and not re.fullmatch(
        r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", slug, re.IGNORECASE,
    )


def parse_models(parser, values):
    models, slugs, ids = [], set(), set()
    for value in values or []:
        slug, separator, model_id = value.partition("=")
        if not separator or not valid_slug(slug) or not model_id or any(char.isspace() for char in model_id):
            parser.error(f"Ожидается slug=model_id: {value}")
        if slug.lower() in slugs or model_id in ids:
            parser.error(f"Повтор slug или model_id: {value}")
        slugs.add(slug.lower())
        ids.add(model_id)
        models.append((slug, model_id))
    return models


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Ожидается целое число больше нуля.")
    return number


def nonnegative_decimal(value):
    number = as_decimal(value)
    if number is None:
        raise argparse.ArgumentTypeError("Ожидается конечное неотрицательное число.")
    return number


def main():
    parser = argparse.ArgumentParser(description="One-shot бенчмарк OpenRouter → TypeScript → Remotion.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    check = subcommands.add_parser("check-models", help="Проверить ID и цены бесплатным GET /models.")
    check.add_argument("--models", nargs="+", required=True, metavar="SLUG=MODEL_ID")
    run = subcommands.add_parser("run", help="Запустить баттл или проверить локальные компоненты.")
    run.add_argument("--prompt-file", type=Path)
    run.add_argument("--system-file", type=Path)
    run.add_argument("--models", nargs="+", metavar="SLUG=MODEL_ID")
    run.add_argument("--out-dir", type=Path, required=True)
    run.add_argument("--max-usd", type=nonnegative_decimal, default=Decimal("20.0"),
                     help="Остановить новые запросы при достижении суммы. Серверный лимит задаётся на ключе.")
    run.add_argument("--duration-frames", type=positive_int, help="По умолчанию 300 кадров (60 для dry-run).")
    run.add_argument("--fps", type=positive_int, default=30)
    run.add_argument("--width", type=positive_int, default=1920)
    run.add_argument("--height", type=positive_int, default=1080)
    run.add_argument("--temperature", type=float, default=None,
                     help="Отправить temperature для моделей, которые его поддерживают.")
    run.add_argument("--reasoning-effort", choices=["none", "low", "medium", "high"], default="high",
                     help="Уровень рассуждений (по умолчанию high). При none поле reasoning опускается.")
    run.add_argument("--max-tokens", type=positive_int, default=32000)
    run.add_argument("--timeout", type=positive_int, default=360,
                     help="Таймаут запроса chat/completions в секундах (по умолчанию 360).")
    run.add_argument("--env-key", default=BENCHMARK_KEY)
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Проверить два встроенных мока без API.")
    mode.add_argument("--render-only", action="store_true", help="Пересобрать сохранённые Submission.tsx без API.")
    args = parser.parse_args()
    models = parse_models(check if args.command == "check-models" else run, args.models)
    if args.command == "check-models":
        return check_models(models)
    if not (args.dry_run or args.render_only) and (args.prompt_file is None or not models):
        run.error("Для запроса к OpenRouter нужны --prompt-file и --models.")
    if args.temperature is not None and not 0 <= args.temperature <= 2:
        run.error("--temperature ожидается в диапазоне от 0 до 2.")
    return run_battle(args, models)


if __name__ == "__main__":
    raise SystemExit(cli(main))
