"""Run a bpy scene and render a repeatable evidence package inside Blender."""

import argparse
import contextlib
import io
import math
import os
import runpy
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import atomic_json, run_media

HERO_SIZE = (1280, 720)
TURNTABLE_SIZE = (960, 540)
FPS = 30


def xyz(vector):
    return [round(float(component), 6) for component in vector]


def bounds(points):
    axes = tuple(zip(*points))
    return Vector(map(min, axes)), Vector(map(max, axes))


def mesh_metrics(scene, camera):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    objects, scene_points = [], []
    vertices = polygons = visible = projected = 0
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            if mesh is None or not mesh.vertices:
                continue
            points = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
            low, high = bounds(points)
            vertices += len(mesh.vertices)
            polygons += len(mesh.polygons)
            objects.append({
                "name": obj.name, "world_bbox_min": xyz(low), "world_bbox_max": xyz(high),
                "z_min": round(low.z, 6), "touches_floor_z0": abs(low.z) <= 0.001,
                "material_count": sum(slot.material is not None for slot in evaluated.material_slots),
                "hidden_from_render": obj.hide_render,
            })
            scene_points.extend((low, high))
            if camera and not obj.hide_render:
                projected += len(points)
                for point in points:
                    u, v, depth = world_to_camera_view(scene, camera, point)
                    visible += (0 <= u <= 1 and 0 <= v <= 1
                                and camera.data.clip_start <= depth <= camera.data.clip_end)
        finally:
            if mesh is not None:
                evaluated.to_mesh_clear()
    low, high = bounds(scene_points) if scene_points else (Vector((-1, -1, 0)), Vector((1, 1, 2)))
    figures = {
        "mesh_objects_count": sum(obj.type == "MESH" for obj in scene.objects),
        "total_vertices": vertices, "total_polygons": polygons,
        "cameras_count": sum(obj.type == "CAMERA" for obj in scene.objects),
        "lights_count": sum(obj.type == "LIGHT" for obj in scene.objects),
        "materials_count": len(bpy.data.materials),
        "has_active_camera": camera is not None, "missing_camera": camera is None,
        "objects": objects, "scene_bbox_min": xyz(low) if scene_points else None,
        "scene_bbox_max": xyz(high) if scene_points else None,
        "camera_visibility_percent": round(100 * visible / projected, 4) if projected else None,
        "camera_visibility_projected_vertices": projected,
        "camera_visibility_method": "Evaluated mesh vertices in the active camera frustum; no occlusion test",
    }
    return figures, (low + high) / 2, max((high - low).length / 2, 0.1)


def aim(obj, center):
    obj.rotation_euler = (center - obj.location).to_track_quat("-Z", "Y").to_euler()


def diagnostic_camera(scene, center, radius, direction, name):
    data = bpy.data.cameras.new(name)
    camera = bpy.data.objects.new(name, data)
    scene.collection.objects.link(camera)
    data.type = "ORTHO"
    data.ortho_scale = radius * 2.2 * HERO_SIZE[0] / HERO_SIZE[1]
    data.clip_end = max(100, 8 * radius)
    camera.location = center + Vector(direction).normalized() * 3 * radius
    aim(camera, center)
    return camera


def render_settings(scene, size, samples):
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = size
    render.resolution_percentage = 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1
    render.use_border = False
    render.use_multiview = False
    render.use_compositing = False
    render.use_sequencer = False
    render.film_transparent = False
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"


def render_image(scene, destination, kind="PNG"):
    settings = scene.render.image_settings
    settings.file_format = kind
    if kind == "JPEG":
        settings.quality = 90
    scene.render.filepath = str(destination)
    started = time.monotonic()
    bpy.ops.render.render(write_still=True, scene=scene.name)
    if not destination.is_file() or not destination.stat().st_size:
        raise RuntimeError(f"Blender produced no {destination.name}")
    return time.monotonic() - started


def brightness(path):
    # Measure the delivered RGB bytes in display space, independently of Blender's color management.
    raw_path = path.with_suffix(".rgb")
    try:
        run_media("ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24",
                  str(raw_path))
        pixels = np.fromfile(raw_path, dtype=np.uint8).reshape((-1, 3))
    finally:
        raw_path.unlink(missing_ok=True)
    luma = pixels @ np.array((0.2126, 0.7152, 0.0722)) / 255
    mean, deviation = float(luma.mean()), float(luma.std())
    return dict(mean_luma=round(mean, 6), std_luma=round(deviation, 6),
                is_blank_or_black=bool(mean < 0.02 or deviation < 0.005))


def clay_material():
    material = bpy.data.materials.new("Harness clay topology")
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    wire = nodes.new("ShaderNodeWireframe")
    wire.use_pixel_size = True
    wire.inputs["Size"].default_value = 0.8
    color = nodes.new("ShaderNodeMixRGB")
    color.inputs[1].default_value = (0.50, 0.54, 0.58, 1)
    color.inputs[2].default_value = (0.025, 0.032, 0.040, 1)
    links.new(wire.outputs["Fac"], color.inputs[0])
    surface = nodes.get("Principled BSDF")
    links.new(color.outputs[0], surface.inputs["Base Color"])
    links.new(color.outputs[0], surface.inputs["Emission Color"])
    surface.inputs["Emission Strength"].default_value = 0.25
    return material


def contact_sheet(views, output, missing_camera):
    source_label = "Диагностическая камера" if missing_camera else "Камера модели"
    labels = (source_label, "Изометрия 3/4", "Вид сверху", "Clay / сетка треугольников")
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/arial.ttf"
    if not font.is_file():
        font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        (directory / "font.ttf").write_bytes(font.read_bytes())
        filters = []
        for index, label in enumerate(labels):
            filename = f"label{index}.txt"
            (directory / filename).write_text(label, encoding="utf-8")
            filters.append(
                f"[{index}:v]scale=640:360,setsar=1,drawtext=fontfile=font.ttf:textfile={filename}:"
                f"fontcolor=white:fontsize=20:x=14:y=12:box=1:boxcolor=black@0.75:boxborderw=6[p{index}]"
            )
        filters.append("[p0][p1][p2][p3]xstack=inputs=4:layout=0_0|640_0|0_360|640_360[out]")
        command = ["ffmpeg", "-nostdin", "-v", "error", "-filter_complex_threads", "1"]
        for path in views:
            command.extend(["-i", str(path)])
        command.extend(["-filter_complex", ";".join(filters), "-map", "[out]", "-frames:v", "1",
                        "-threads", "1", "-update", "1", str(output)])
        result = subprocess.run(command, cwd=directory, capture_output=True, timeout=90, check=False)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))


def render_views(scene, output, hero, center, radius, samples, missing_camera):
    # Diagnostic cameras and material overrides are added after saving the submission blend.
    scene.camera = diagnostic_camera(scene, center, radius, (6, -8, 6), "Harness three-quarter")
    iso_camera = scene.camera
    render_settings(scene, (640, 360), min(samples, 4))
    with tempfile.TemporaryDirectory(dir=output) as temp:
        temp = Path(temp)
        iso = temp / "iso.png"
        top = temp / "top.png"
        clay = temp / "clay.png"
        render_image(scene, iso)
        scene.camera = diagnostic_camera(scene, center, radius, (0, 0, 1), "Harness top")
        render_image(scene, top)
        scene.camera = iso_camera
        layer = bpy.context.view_layer
        original_material = layer.material_override
        layer.material_override = clay_material()
        try:
            render_image(scene, clay)
        finally:
            layer.material_override = original_material
        contact_sheet((hero, iso, top, clay), output / "views_2x2.png", missing_camera)


def orbit(scene, output, center, radius, count, samples, engine):
    frames = output / "turntable_frames"
    frames.mkdir()
    camera = diagnostic_camera(scene, center, radius, (0, -1, 0.44), "Harness orbit")
    scene.camera = camera
    render_settings(scene, TURNTABLE_SIZE, samples)
    if engine == "eevee":
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.eevee.taa_render_samples = samples
    else:
        scene.cycles.max_bounces = 3
        scene.cycles.denoising_input_passes = "RGB"
        scene.render.use_persistent_data = True
    started = time.monotonic()
    for index in range(count):
        angle = math.tau * index / count
        camera.location = center + radius * Vector((3 * math.sin(angle), -3 * math.cos(angle), 1.32))
        aim(camera, center)
        render_image(scene, frames / f"f_{index + 1:04d}.jpg", "JPEG")
    image_seconds = time.monotonic() - started
    run_media("ffmpeg", "-nostdin", "-v", "error", "-framerate", str(FPS), "-start_number", "1",
              "-i", str(frames / "f_%04d.jpg"), "-frames:v", str(count), "-an",
              "-vf", "scale=in_range=full:out_range=tv,format=yuv420p", "-c:v", "libx264",
              "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-color_range", "tv",
              "-movflags", "+faststart",
              str(output / "turntable.mp4"), timeout=180)
    return {"frames": count, "size": list(TURNTABLE_SIZE), "fps": FPS, "samples": samples,
            "engine": scene.render.engine, "device": "CPU" if engine == "cycles" else "GPU",
            "denoiser": "OPENIMAGEDENOISE" if engine == "cycles" else None,
            "frame_render_seconds": round(image_seconds, 3),
            "seconds": round(time.monotonic() - started, 3)}


def run_scene(args):
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    evidence = ("metrics.json", "exec_log.txt", "render_error.txt", "hero.png", "views_2x2.png",
                "scene.blend", "turntable_frames", "turntable.mp4")
    if any((output / name).exists() for name in evidence):
        raise FileExistsError("Harness output already contains evidence from a previous run")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    figures = {"status": "ok", "render_status": "not_started", "blender_version": bpy.app.version_string}
    log = io.StringIO()
    started = time.monotonic()
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        try:
            runpy.run_path(str(args.script.resolve()), run_name="__main__")
        except BaseException:
            traceback.print_exc(file=log)
            figures["status"] = "exec_error"
    figures["exec_seconds"] = round(time.monotonic() - started, 4)
    (output / "exec_log.txt").write_text(log.getvalue() or "Finished without Python output.\n", encoding="utf-8")
    if figures["status"] == "exec_error":
        atomic_json(output / "metrics.json", figures)
        return
    try:
        scene = bpy.context.scene
        render_settings(scene, HERO_SIZE, args.samples)
        bpy.context.view_layer.update()
        camera = scene.camera if scene.camera and scene.camera.type == "CAMERA" else None
        metrics, center, radius = mesh_metrics(scene, camera)
        figures.update(metrics)
        if camera is None:
            scene.camera = diagnostic_camera(scene, center, radius, (6, -8, 6), "Harness missing-camera diagnostic")
        bpy.ops.wm.save_as_mainfile(filepath=str(output / "scene.blend"))
        hero = output / "hero.png"
        hero_seconds = render_image(scene, hero)
        figures["hero"] = {
            "size": list(HERO_SIZE), "engine": "CYCLES", "device": "CPU", "denoiser": "OPENIMAGEDENOISE",
            "samples": args.samples, "seconds": round(hero_seconds, 3), **brightness(hero),
        }
        render_views(scene, output, hero, center, radius, args.samples, camera is None)
        if args.turntable_frames:
            figures["turntable"] = orbit(scene, output, center, radius, args.turntable_frames,
                                         args.orbit_samples, args.orbit_engine)
        figures["render_status"] = "ok"
    except Exception:
        figures["render_status"] = "render_error"
        (output / "render_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    finally:
        atomic_json(output / "metrics.json", figures)


def probe(args):
    scene = bpy.context.scene
    if args.probe == "devices":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        devices = {}
        for backend in ("CUDA", "OPTIX", "HIP", "ONEAPI"):
            try:
                devices[backend] = [
                    {"name": device.name, "type": device.type}
                    for device in prefs.get_devices_for_type(backend) if device.type == backend
                ]
            except (RuntimeError, ValueError):
                devices[backend] = []
        atomic_json(args.out / "cycles_devices.json", {"blender_version": bpy.app.version_string, "devices": devices})
        return
    scene.render.engine = "BLENDER_EEVEE_NEXT" if args.probe == "eevee" else "BLENDER_WORKBENCH"
    scene.render.resolution_x, scene.render.resolution_y = 160, 90
    scene.render.resolution_percentage = 100
    seconds = render_image(scene, args.out / f"{args.probe}_probe.png")
    atomic_json(args.out / f"{args.probe}_probe.json",
                {"engine": scene.render.engine, "resolution": [160, 90], "seconds": round(seconds, 3)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--script", type=Path)
    source.add_argument("--probe", choices=("devices", "eevee", "workbench"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--turntable-frames", type=int, default=90)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument("--orbit-samples", type=int)
    parser.add_argument("--orbit-engine", choices=("cycles", "eevee"), default="eevee")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if args.orbit_samples is None:
        args.orbit_samples = 8 if args.orbit_engine == "eevee" else 2
    if args.turntable_frames < 0 or min(args.samples, args.orbit_samples) < 1:
        parser.error("Use nonnegative frames and positive sample counts")
    if args.probe:
        args.out = args.out.resolve()
        args.out.mkdir(parents=True, exist_ok=True)
        probe(args)
    else:
        run_scene(args)
