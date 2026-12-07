"""Run a blind bpy benchmark or a single Vision revision, with an offline mock."""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from dotenv import dotenv_values

from common import ROOT, PipelineError, atomic_json, cli, data_hash, file_hash, read_json
from motion_battle_runner import (
    BENCHMARK_KEY, FENCE, as_decimal, as_dict, nonnegative_decimal, openrouter_request,
    parse_models, positive_int,
)

DEFAULT_MODELS = [
    "claude=anthropic/claude-opus-5.5", "gpt=openai/gpt-6.2-sol", "gemini=google/gemini-4-neon",
]
HARNESS = ROOT / "pipeline/blender_harness.py"
SYSTEM = """You write self-contained Python scenes for Blender 4.5 LTS headless.
Return the complete script in one Python Markdown fence. Use bpy and Blender's built-in libraries.
Create the scene from empty startup data, with an active camera, models, materials and lights.
Keep the script procedural. Do not access files, the network, shell commands or external assets.
The benchmark harness handles saving and rendering. Leave the finished scene in bpy.context.scene."""
VISION = """Revise your round-one script in one attempt. Compare the render and diagnostic views with the
original brief. Use the geometry measurements and traceback to fix visible defects or execution errors.
If renders are missing, use the available evidence. Return the entire replacement script in one Python fence."""
MOCK_BRIEF = "Create a small stylized orbital robot on a pedestal with teal and copper painted metal."
MOCK_VALID = '''import bpy
from mathutils import Vector


def material(name, color, metallic=0.0, glow=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = 0.30
    shader.inputs["Emission Color"].default_value = mat.diffuse_color
    shader.inputs["Emission Strength"].default_value = glow
    return mat


def finish(name, mat, bevel=0):
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = True
    if bevel:
        modifier = obj.modifiers.new("Soft edge", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def cylinder(name, radius, depth, location, mat):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=radius, depth=depth, location=location)
    return finish(name, mat, 0.035)


def sphere(name, location, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, location=location)
    bpy.context.object.scale = scale
    return finish(name, mat)


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


blue = material("Ocean enamel", (0.03, 0.30, 0.29), 0.46)
copper = material("Burnished copper", (0.75, 0.24, 0.06), 0.65)
dark = material("Inky rubber", (0.025, 0.035, 0.055), 0.18)
glow = material("Aqua indicator", (0.035, 0.85, 0.65), glow=2.2)

cylinder("Pedestal", 1.48, 0.22, (0, 0, 0.11), dark)
cylinder("Copper trim", 1.36, 0.12, (0, 0, 0.28), copper)
cylinder("Pedestal top", 1.29, 0.10, (0, 0, 0.38), blue)
cylinder("Robot foot", 0.29, 0.49, (0, 0, 0.64), copper)
sphere("Teal robot shell", (0, 0, 1.37), (0.82, 0.60, 0.70), blue)
sphere("Visor", (0, -0.47, 1.49), (0.59, 0.22, 0.32), dark)
for x in (-0.23, 0.23):
    sphere("Glowing eye", (x, -0.665, 1.50), (0.098, 0.048, 0.135), glow)
for x in (-0.83, 0.83):
    sphere("Copper antenna hinge", (x, 0, 1.42), (0.14, 0.22, 0.23), copper)
    sphere("Antenna", (x * 1.08, 0, 1.73), (0.048, 0.048, 0.26), dark)
    sphere("Antenna tip", (x * 1.08, 0, 1.98), (0.082, 0.082, 0.082), glow)

scene = bpy.context.scene
scene.world = bpy.data.worlds.new("Slate studio")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.15, 0.20, 0.29, 1)
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.34
bpy.ops.object.camera_add(location=(3.3, -6.9, 3.2))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 4.9
aim(scene.camera, (0, 0, 1.02))
for name, location, energy, size, color in (
    ("Warm key", (-3.5, -4.5, 5), 620, 4, (1, 0.78, 0.59)),
    ("Cool fill", (4, -1.5, 3), 390, 4, (0.59, 0.75, 1)),
    ("Warm rim", (0, 4, 4.5), 760, 3, (1, 0.56, 0.30)),
):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.size, data.color = energy, size, color
    light = bpy.data.objects.new(name, data)
    scene.collection.objects.link(light)
    light.location = location
    aim(light, (0, 0, 1))
'''
MOCK_SCENES = {"mock-valid": MOCK_VALID, "mock-broken": 'import bpy\nbpy.ops.mesh.intentional_missing_operator()\n'}
ARTIFACTS = ("raw_response.md", "api_response.json", "scene.py", "scene.blend", "hero.png", "views_2x2.png",
             "turntable.mp4", "metrics.json", "exec_log.txt", "render_error.txt", "harness.log")


def find_blender(explicit):
    if explicit:
        resolved = shutil.which(explicit)
        if not resolved:
            raise PipelineError(f"Blender not found: {explicit}")
        return Path(resolved).resolve()
    path = shutil.which("blender")
    if path:
        return Path(path).resolve()
    candidates = sorted((ROOT / ".tools/blender").rglob("blender.exe"), reverse=True)
    if not candidates:
        for root in (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation",
                     Path.home() / "scoop/apps/blender/current",
                     Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"):
            candidates = sorted(root.glob("**/blender.exe"), reverse=True)
            if candidates:
                break
    if not candidates:
        raise PipelineError("Blender not found. Pass --blender with the path to the executable.")
    return candidates[0].resolve()


def extract_python(raw):
    candidates, unlabeled = [], []
    for match in FENCE.finditer(raw):
        code = match["code"].strip()
        if not code:
            continue
        language = match["language"].lower()
        if language in ("python", "py", "python3"):
            candidates.append(code)
        elif not language:
            unlabeled.append(code)
    candidates = candidates or unlabeled
    if not candidates:
        raise PipelineError("Expected a nonempty Python code fence.")
    # Syntax failures belong to the Blender execution phase and produce a full traceback.
    return max(candidates, key=lambda code: (bool(re.search(r"(?m)^[ \t]*import[ \t]+bpy\b", code)), len(code))) + "\n"


def round_two_content(brief, folder, previous):
    hashes = previous.get("sha256", {})
    text_files = ("scene.py", "metrics.json", "exec_log.txt")
    images = ("hero.png", "views_2x2.png")
    actual_hashes = evidence_hashes(folder)
    for name in sorted(hashes.keys() | actual_hashes.keys()):
        if actual_hashes.get(name) != hashes.get(name):
            raise PipelineError(f"Round-one artifact missing or changed: {folder.name}/{name}")
    sections = [f"Original brief\n{brief}", VISION]
    retry_from_raw = previous.get("status") in ("parse_error", "empty_output") or not (folder / "scene.py").is_file()
    if retry_from_raw or previous.get("error"):
        sections.append(
            f"Round-one status: {previous.get('status')}. Finish reason: {previous.get('finish_reason')}."
            f"\nError: {previous.get('error')}"
        )
    if retry_from_raw:
        text_files = ("raw_response.md", "metrics.json", "exec_log.txt")
    for name in text_files:
        path = folder / name
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            if name == "raw_response.md" and len(content) > 24_000:
                content = content[:24_000] + "\n[Response truncated]"
            if name == "metrics.json":
                metrics = as_dict(json.loads(content))
                objects = metrics.get("objects")
                if isinstance(objects, list) and len(objects) > 40:
                    def near_floor(item):
                        z_min = as_dict(item).get("z_min")
                        return not isinstance(z_min, (int, float)) or abs(z_min) <= 0.01

                    metrics["objects"] = sorted(objects, key=near_floor)[:40]
                    metrics["objects_omitted_count"] = len(objects) - len(metrics["objects"])
                    content = json.dumps(metrics, ensure_ascii=False, separators=(",", ":"))
            sections.append(f"--- {name} ---\n{content}")
    content = [{"type": "text", "text": "\n\n".join(sections)}]
    for name in images:
        if name in hashes:
            encoded = base64.b64encode((folder / name).read_bytes()).decode("ascii")
            content.append({"type": "text", "text": name})
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}})
    return content


def key_usage(key):
    status, payload = openrouter_request("/auth/key", key=key)
    data = as_dict(as_dict(payload).get("data"))
    usage, limit, remaining = (as_decimal(data.get(field)) for field in ("usage", "limit", "limit_remaining"))
    if status != 200 or usage is None or limit is None or remaining is None:
        raise PipelineError(f"GET /auth/key did not return a usable capped-key balance (HTTP {status}).")
    return {"usage": usage, "limit": limit, "limit_remaining": remaining}


def reserve(model, max_tokens, messages, images):
    prices = as_dict(model.get("pricing"))
    context = model.get("context_length")
    capacity = as_dict(model.get("top_provider")).get("max_completion_tokens")
    if (not isinstance(context, int) or not isinstance(capacity, int) or max_tokens > min(context, capacity)
            or any(as_decimal(prices.get(field)) is None for field in ("prompt", "completion"))):
        raise PipelineError(f"No usable pricing/token ceiling for {model['id']} at max-tokens={max_tokens}.")

    text_bytes = 0
    for message in messages:
        content = message["content"]
        if isinstance(content, str):
            text_bytes += len(content.encode("utf-8"))
        else:
            text_bytes += sum(len(part["text"].encode("utf-8")) for part in content if part["type"] == "text")
    est_input_tokens = min(context, (text_bytes + 1) // 2 + images * 4096 + 2048)
    tiers = [prices]
    for override in prices.get("overrides") or []:
        threshold = as_decimal(override.get("min_prompt_tokens"))
        if threshold is not None and threshold <= est_input_tokens:
            tiers.append(override)

    def rate(*fields):
        return max(as_decimal(tier.get(field)) or Decimal(0) for tier in tiers for field in fields)

    input_rate = rate("prompt")
    output_rate = rate("completion", "internal_reasoning")
    image_rate = rate("image")
    request_rate = rate("request")
    reserve_usd = est_input_tokens * input_rate + max_tokens * output_rate + images * image_rate + request_rate
    limits = {"prompt": float(input_rate * 1_000_000), "completion": float(output_rate * 1_000_000),
              "request": float(request_rate)}
    if images and any(as_decimal(tier.get("image")) is not None for tier in tiers):
        limits["image"] = float(image_rate)
    return reserve_usd, limits


def render_submission(args, blender, folder):
    command = [
        str(blender), "--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
        "--python-exit-code", "17", "--python", str(HARNESS), "--", "--script", str(folder / "scene.py"),
        "--out", str(folder), "--samples", str(args.samples), "--turntable-frames", str(args.turntable_frames),
        "--orbit-engine", args.orbit_engine,
    ]
    if args.orbit_samples is not None:
        command.extend(["--orbit-samples", str(args.orbit_samples)])
    # Pass only the system variables Blender/FFmpeg need. Model scripts must never be given API credentials.
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PROGRAMFILES",
               "PROGRAMFILES(X86)", "PROGRAMDATA", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
               "LD_LIBRARY_PATH", "LANG", "LC_ALL"}
    env = {name: value for name, value in os.environ.items() if name.upper() in allowed}
    with tempfile.TemporaryDirectory(prefix="blender-battle-") as work, (folder / "harness.log").open("wb") as log:
        env.update(TEMP=work, TMP=work, TMPDIR=work, PYTHONIOENCODING="utf-8")
        result = subprocess.run(command, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=args.blender_timeout, check=False)
    path = folder / "metrics.json"
    if not path.exists():
        return "harness_error", None
    metrics = read_json(path)
    if result.returncode or metrics["render_status"] == "render_error":
        return "render_error", metrics
    return metrics["status"], metrics


def evidence_hashes(folder):
    paths = [folder / name for name in ARTIFACTS]
    paths.extend(sorted((folder / "turntable_frames").glob("f_*.jpg")))
    return {path.relative_to(folder).as_posix(): file_hash(path) for path in paths if path.is_file()}


def save_summary(out, summary):
    atomic_json(out / "summary.json", summary)
    lines = [
        f"# Blender battle · round {summary['round']} · {summary['mode']}", "",
        f"OpenRouter requests: {summary['openrouter_completion_requests']}",
        f"Known cost: USD {summary['known_cost_usd']}",
    ]
    if summary["stop_reason"]:
        lines.append(f"Stopped: {summary['stop_reason']}")
    lines.extend(["", "| Model | Status | Usage | USD | Latency s | Finish | Meshes | Vertices | Polygons | SHA-256 scene.py |",
                  "|---|---|---|---:|---:|---|---:|---:|---:|---|"])
    for row in summary["results"]:
        metrics = row.get("metrics") or {}
        cols = (row["model_id"], row["status"], json.dumps(row["usage"], ensure_ascii=False), row["cost_usd"],
                row["latency_seconds"], row["finish_reason"], metrics.get("mesh_objects_count"),
                metrics.get("total_vertices"), metrics.get("total_polygons"), row["sha256"].get("scene.py"))
        lines.append("| " + " | ".join("—" if item is None else str(item).replace("|", "&#124;") for item in cols) + " |")
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(args, models):
    blender = find_blender(args.blender)
    out = args.out.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise PipelineError(f"Output directory is not empty: {out}")
    if args.round == 2:
        prior = read_json(args.round_one / "summary.json")
        source_rounds = (1, 2) if args.allow_source_round_2 else (1,)
        if prior["round"] not in source_rounds or (prior["mode"] == "mock") != args.mock:
            raise PipelineError(f"Provide a source run in the same mode from round {source_rounds}.")
        previous_rows = {row["slug"]: row for row in prior["results"]}
        previous_models = [(row["slug"], row["model_id"]) for row in prior["results"]]
        if args.allow_source_round_2:
            if any(model not in previous_models for model in models):
                raise PipelineError("Round-two model slugs and IDs must match their source results.")
        elif previous_models != models:
            raise PipelineError("Round-two model IDs and order must match round one.")
        system = (args.round_one / "system_prompt.txt").read_text(encoding="utf-8")
        brief = (args.round_one / "user_prompt.txt").read_text(encoding="utf-8")
        if any(data_hash(text) != prior[field] for text, field in (
            (system, "system_prompt_sha256"), (brief, "user_prompt_sha256"),
        )):
            raise PipelineError("Round-one prompts changed.")
        # Validate all evidence before any request can cost money.
        contents = {slug: round_two_content(brief, args.round_one / slug, previous_rows[slug]) for slug, _ in models}
    else:
        system = args.system_prompt.read_text(encoding="utf-8-sig") if args.system_prompt else SYSTEM
        brief = args.prompt.read_text(encoding="utf-8-sig") if args.prompt else MOCK_BRIEF
        if not system.strip() or not brief.strip():
            raise PipelineError("Both prompts must contain text.")
        contents = {slug: brief for slug, _ in models}

    key, catalog = None, {}
    if not args.mock:
        key = (os.environ.get(BENCHMARK_KEY) or dotenv_values(ROOT / ".env", interpolate=False).get(BENCHMARK_KEY) or "").strip()
        if not key:
            raise PipelineError(f"Set {BENCHMARK_KEY} for the live run.")
        status, response = openrouter_request("/models")
        if status != 200 or not isinstance(as_dict(response).get("data"), list):
            raise PipelineError(f"GET /models failed (HTTP {status}).")
        catalog = {model["id"]: model for model in response["data"]}
        for _, model_id in models:
            model = catalog.get(model_id, {})
            params = model.get("supported_parameters") or []
            if "reasoning" not in params or "image" not in as_dict(model.get("architecture")).get("input_modalities", []):
                raise PipelineError(f"{model_id} is missing advertised reasoning or image input.")

    out.mkdir(parents=True, exist_ok=True)
    # Lock creation of an otherwise empty output directory across competing invocations.
    with (out / "system_prompt.txt").open("x", encoding="utf-8") as handle:
        handle.write(system)
    (out / "user_prompt.txt").write_text(brief, encoding="utf-8")
    spent = Decimal(0)
    summary = {
        "round": args.round, "mode": "mock" if args.mock else "live",
        "started_at_utc": datetime.now(timezone.utc).isoformat(), "blender": str(blender),
        "max_budget_usd": str(args.max_budget_usd), "known_cost_usd": "0.00",
        "max_tokens": args.max_tokens, "reasoning_effort": args.reasoning_effort,
        "system_prompt_sha256": data_hash(system), "user_prompt_sha256": data_hash(brief),
        "openrouter_completion_requests": 0, "round_one": str(args.round_one) if args.round_one else None,
        "results": [], "stop_reason": None,
    }
    save_summary(out, summary)
    for slug, model_id in models:
        folder = out / slug
        folder.mkdir()
        row = dict(slug=slug, model_id=model_id, status="started", usage={}, cost_usd=None,
                   latency_seconds=None, finish_reason=None, sha256={}, metrics=None)
        summary["results"].append(row)
        try:
            messages = [{"role": "system", "content": system}, {"role": "user", "content": contents[slug]}]
            row["messages_sha256"] = data_hash(messages)
            if args.mock:
                raw = f"```python\n{MOCK_SCENES[slug]}```\n"
                response = {"mock": True, "usage": {"cost": 0}, "choices": [
                    {"finish_reason": "stop", "message": {"content": raw}},
                ]}
                row.update(usage=response["usage"], cost_usd="0.00", finish_reason="stop")
                atomic_json(folder / "api_response.json", response)
            else:
                images = 0 if args.round == 1 else sum(part["type"] == "image_url" for part in contents[slug])
                reserved, max_price = reserve(catalog[model_id], args.max_tokens, messages, images)
                before = key_usage(key)
                available = args.max_budget_usd - spent
                row["budget_reserved_usd"] = str(reserved)
                row["key_before"] = {name: str(value) for name, value in before.items()}
                if reserved > min(available, before["limit_remaining"]):
                    raise PipelineError(f"Budget stopped before {model_id}: reserve USD {reserved}.")
                payload = {
                    "model": model_id, "messages": messages, "stream": False, "usage": {"include": True},
                    "max_tokens": args.max_tokens, "reasoning": {"effort": args.reasoning_effort},
                    "provider": {"require_parameters": True, "allow_fallbacks": False, "max_price": max_price},
                }
                summary["openrouter_completion_requests"] += 1
                started = time.monotonic()
                try:
                    status, response = openrouter_request("/chat/completions", key=key, payload=payload, timeout=args.api_timeout)
                    row.update(http_status=status, latency_seconds=round(time.monotonic() - started, 3))
                    atomic_json(folder / "api_response.json", response)
                    row["usage"] = as_dict(as_dict(response).get("usage"))
                    cost = as_decimal(row["usage"].get("cost"))
                    if cost is not None:
                        spent += cost
                        row["cost_usd"] = str(cost)
                    choices = as_dict(response).get("choices") or []
                    choice = as_dict(choices[0]) if isinstance(choices, list) and choices else {}
                    row["finish_reason"] = choice.get("finish_reason")
                    raw = as_dict(choice.get("message")).get("content")
                    if isinstance(raw, str):
                        (folder / "raw_response.md").write_text(raw, encoding="utf-8")
                finally:
                    after = key_usage(key)
                    row["key_after"] = {name: str(value) for name, value in after.items()}
                if (spent > args.max_budget_usd or (cost is not None and cost > reserved)
                        or after["usage"] - before["usage"] > min(reserved, available)):
                    raise PipelineError(f"Budget stopped after {model_id}: reconcile usage before continuing.")
                if status != 200 or cost is None:
                    raise PipelineError(f"Incomplete OpenRouter completion for {model_id} (HTTP {status}).")
                if not isinstance(raw, str) or not raw:
                    row.update(status="empty_output", error=f"Empty completion content (finish_reason={row.get('finish_reason')})")
                    (folder / "raw_response.md").write_text("", encoding="utf-8")
                    continue
            (folder / "raw_response.md").write_text(raw, encoding="utf-8")
            try:
                code = extract_python(raw)
            except PipelineError as error:
                row.update(status="parse_error", error=str(error))
                continue
            (folder / "scene.py").write_text(code, encoding="utf-8")
            try:
                row["status"], row["metrics"] = render_submission(args, blender, folder)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                row.update(status="harness_error", error=type(error).__name__)
            print(f"{slug}: {row['status']}", flush=True)
        except (PipelineError, OSError, ValueError) as error:
            row.update(status="stopped", error=str(error))
            summary["stop_reason"] = str(error)
            break
        finally:
            row["sha256"] = evidence_hashes(folder)
            summary["known_cost_usd"] = str(spent) if not args.mock else "0.00"
            save_summary(out, summary)
    if args.mock:
        return int([row["status"] for row in summary["results"]] != ["ok", "exec_error"])
    return int(any(row["status"] != "ok" for row in summary["results"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", action="store_true", help="Run baked-in scenes without OpenRouter calls.")
    mode.add_argument("--live", action="store_true", help="Enable billable calls using the benchmark key.")
    parser.add_argument("--round", type=int, choices=(1, 2), default=1)
    parser.add_argument("--round-one", type=Path, help="Round-one output directory for a round-two run.")
    parser.add_argument("--allow-source-round-2", action="store_true",
                        help="Allow a round-two source and a subset of source models with --round 2.")
    parser.add_argument("--system-prompt", type=Path)
    parser.add_argument("--prompt", type=Path)
    parser.add_argument("--model", action="append", metavar="SLUG=ID")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blender")
    parser.add_argument("--turntable-frames", type=int, default=90)
    parser.add_argument("--samples", type=positive_int, default=32)
    parser.add_argument("--orbit-samples", type=positive_int)
    parser.add_argument("--orbit-engine", choices=("cycles", "eevee"), default="eevee")
    parser.add_argument("--api-timeout", type=positive_int, default=360)
    parser.add_argument("--blender-timeout", type=positive_int, default=1800)
    parser.add_argument("--max-tokens", type=positive_int, default=32000)
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high"), default="medium")
    parser.add_argument("--max-budget-usd", type=nonnegative_decimal, default=Decimal(0))
    args = parser.parse_args()
    if args.turntable_frames < 0:
        parser.error("--turntable-frames must be nonnegative.")
    if args.live and args.max_budget_usd <= 0:
        parser.error("--live requires a positive --max-budget-usd.")
    if args.round == 2:
        if not args.round_one or args.prompt or args.system_prompt:
            parser.error("--round 2 requires --round-one and uses the original prompts.")
        args.round_one = args.round_one.resolve()
    if args.round == 1 and (args.round_one or (args.live and not args.prompt)):
        parser.error("--round 1 live requires --prompt and does not take --round-one.")
    if args.round == 1 and args.allow_source_round_2:
        parser.error("--allow-source-round-2 requires --round 2.")
    if args.mock and args.model:
        parser.error("--mock uses two fixed fixtures.")
    models = list((slug, slug) for slug in MOCK_SCENES) if args.mock else parse_models(parser, args.model or DEFAULT_MODELS)
    return run(args, models)


if __name__ == "__main__":
    raise SystemExit(cli(main))
