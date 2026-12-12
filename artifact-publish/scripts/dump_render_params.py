import json
import sys
from pathlib import Path

import bpy


def describe():
    scene = bpy.context.scene
    view = scene.view_settings
    world = scene.world
    environment = {'color': list(world.color)} if world else {}
    if world and world.use_nodes:
        for node in world.node_tree.nodes:
            if node.type == 'BACKGROUND':
                environment.update(
                    color=list(node.inputs['Color'].default_value),
                    strength=node.inputs['Strength'].default_value,
                )
            elif node.type == 'TEX_ENVIRONMENT' and node.image:
                environment['hdri'] = node.image.name
    lights = [
        {'name': obj.name, 'type': obj.data.type, 'power': obj.data.energy, 'color': list(obj.data.color)}
        for obj in scene.objects
        if obj.type == 'LIGHT'
    ]
    camera = scene.camera
    return {
        'engine': scene.render.engine,
        'samples': scene.cycles.samples,
        'exposure': view.exposure,
        'view_transform': view.view_transform,
        'look': view.look,
        'world': environment,
        'lights': lights,
        'camera': {'name': camera.name, 'lens': camera.data.lens} if camera else None,
        'render': Path(bpy.path.abspath(scene.render.filepath)).name,
    }


if __name__ == '__main__':
    source, dest = sys.argv[-2:]
    bpy.ops.wm.open_mainfile(filepath=source, use_scripts=False)
    Path(dest).write_text(json.dumps(describe(), ensure_ascii=False, indent=2), encoding='utf-8')
