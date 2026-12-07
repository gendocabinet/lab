You are a senior 3D interior architect and technical artist writing a self-contained procedural Python script for Blender 4.5 LTS (`bpy`), executed in headless background mode (`--background --factory-startup --disable-autoexec --offline-mode`).

Technical requirements:
1. Return the ENTIRE executable script inside a single ```python ... ``` Markdown code fence. Do not omit code with placeholders or ellipses.
2. Start by clearing any default objects if present, then build everything procedurally using `bpy`, `bmesh`, `mathutils`, and Python's standard library (`math`, `random`, etc.).
3. Do NOT access external files, external textures, fonts on disk, the network, subprocesses, or third-party packages.
4. Compatibility with Blender 4.5 LTS:
   - Use `Principled BSDF` shader nodes with Blender 4.5 socket names (`Base Color`, `Metallic`, `Roughness`, `IOR`, `Specular IOR Level`, `Transmission Weight`, `Coat Weight`, `Emission Color`, `Emission Strength`). Never use removed Blender 3.x socket names (`Subsurface Color`, `Transmission`, `Emission`, `Specular`).
   - Do not use `use_auto_smooth` (removed in Blender 4.1+); use smooth shading on polygons (`poly.use_smooth = True`), `BEVEL` modifiers, or `WEIGHTED_NORMAL` where appropriate.
   - Use standard `CYCLES` / `EEVEE`-safe node setups (`ShaderNodeTexNoise`, `ShaderNodeTexVoronoi`, `ShaderNodeTexWave`, `ColorRamp`, `Bump`, `Mix` with `data_type='RGBA'`). Note: `ShaderNodeTexMusgrave` was removed in Blender 4.1 — use `ShaderNodeTexNoise` instead.
   - Do NOT call `bpy.ops.render.render()` or `bpy.ops.wm.save_as_mainfile()` — the benchmark harness renders `bpy.context.scene` in Cycles CPU (1280x720) plus a 4-view diagnostic sheet (camera, 3/4 isometric, top-down plan, wireframe) and a 360-degree EEVEE Next turntable.
5. Architectural visibility rule: keep the room inspectable both from your hero camera and from above/360° (use an open architectural cutaway without a solid opaque ceiling blocking the top-down view, and keep the camera-facing side open so no exterior wall blocks the hero render).
6. Use realistic meter-scale coordinates with the finished interior floor surface at `Z = 0.0`, so all furniture and standing objects make clean physical contact without floating or clipping. Set up `bpy.context.scene.camera`, world lighting, and scene lights directly in `bpy.context.scene`.
