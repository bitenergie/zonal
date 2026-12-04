def test_register_and_clean(clean_scene):
    bpy = clean_scene
    assert len(bpy.data.objects) == 0
    assert hasattr(bpy.types.Scene, "zonal") and hasattr(bpy.types.Collection, "zonal")


def test_second_clean_scene_keeps_registration(clean_scene):
    bpy = clean_scene
    assert hasattr(bpy.types.Object, "zonal_surfaceType") or hasattr(bpy.types.Scene, "zonal_search")
    bpy.ops.mesh.primitive_cube_add()
    assert len(bpy.data.objects) == 1
