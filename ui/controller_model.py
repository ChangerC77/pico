"""Load the PICO Unity SDK's PICO 4 Ultra controller meshes for the pose viewer."""

import ctypes
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image


def _read_fbx(path):
    from vtkmodules.vtkIOGeometry import vtkOBJReader

    # Assimp bakes the FBX node transforms and triangulates the rest pose.
    # The intermediate OBJ keeps the UV coordinates and needs no sidecar files.
    assimp = ctypes.CDLL("libassimp.so.5")
    assimp.aiImportFile.argtypes = [ctypes.c_char_p, ctypes.c_uint]
    assimp.aiImportFile.restype = ctypes.c_void_p
    assimp.aiExportScene.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    assimp.aiReleaseImport.argtypes = [ctypes.c_void_p]
    assimp.aiReleaseImport.restype = None
    assimp.aiGetErrorString.restype = ctypes.c_char_p
    triangulate, pretransform_vertices = 0x8, 0x100
    scene = assimp.aiImportFile(os.fsencode(path), triangulate | pretransform_vertices)
    if not scene:
        raise ValueError(f"{path.name}: {assimp.aiGetErrorString().decode(errors='replace')}")
    try:
        with TemporaryDirectory() as temp:
            obj = Path(temp) / "controller.obj"
            if assimp.aiExportScene(scene, b"objnomtl", os.fsencode(obj), 0) != 0:
                raise ValueError(assimp.aiGetErrorString().decode(errors="replace"))
            reader = vtkOBJReader()
            reader.SetFileName(str(obj))
            reader.Update()
            return reader.GetOutput()
    finally:
        assimp.aiReleaseImport(scene)


def load_controller(side):
    """Return local vertices in tracking metres, triangles, and per-face albedo."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.vtkFiltersCore import vtkCellDataToPointData, vtkCleanPolyData, vtkDecimatePro

    default = Path.home() / "umi-headset-client" / "PICO Unity Integration SDK"
    sdk = Path(os.environ.get("PICO_UNITY_SDK", default)).expanduser()
    model_dir = sdk / "Assets/Resources/Controller/PICO 4U"
    path = model_dir / "Animation/mesh" / f"o_com_PICO4U_{side}_01.fbx"
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}，可用 PICO_UNITY_SDK 指定 SDK 根目录")
    source = _read_fbx(path)
    if not source.GetNumberOfPolys() or source.GetPointData().GetTCoords() is None:
        raise ValueError(f"{path.name} 缺少三角面或贴图坐标")

    def triangles(poly):
        return vtk_to_numpy(poly.GetPolys().GetConnectivityArray()).reshape(-1, 3)

    # Sample before welding UV seams. Transferring colors along the surface
    # keeps the black buttons distinct from the adjacent white faceplate.
    uv = vtk_to_numpy(source.GetPointData().GetTCoords())[triangles(source)].mean(axis=1)
    with Image.open(model_dir / "Textures/o_com_sparrow_01_b.png") as image:
        texture = np.asarray(image.convert("RGB"))
    height, width = texture.shape[:2]
    cols = np.clip((uv[:, 0] * width).astype(int), 0, width - 1)
    rows = np.clip(((1 - uv[:, 1]) * height).astype(int), 0, height - 1)
    albedo = numpy_to_vtk(texture[rows, cols] / 255.0, deep=True)
    albedo.SetName("Albedo")
    source.GetCellData().SetScalars(albedo)
    clean = vtkCleanPolyData()
    clean.SetInputData(source)
    colors = vtkCellDataToPointData()
    colors.SetInputConnection(clean.GetOutputPort())
    simplify = vtkDecimatePro()
    simplify.SetInputConnection(colors.GetOutputPort())
    simplify.PreserveTopologyOn()
    simplify.SetFeatureAngle(50)
    simplify.SetTargetReduction(max(0.0, 1.0 - 750 / source.GetNumberOfPolys()))
    simplify.Update()
    mesh = simplify.GetOutput()
    faces = triangles(mesh)
    vertices = vtk_to_numpy(mesh.GetPoints().GetData())
    face_colors = vtk_to_numpy(mesh.GetPointData().GetArray("Albedo"))[faces].mean(axis=1)

    # The SDK's two 4U prefabs rotate the Unity-imported FBX by 180° about Y.
    # Combined with the Unity/FBX and Unity/tracking handedness conversions,
    # the Assimp X/Y/Z axes already match tracking. Keep the FBX grip origin.
    return vertices * 0.01, faces, face_colors
