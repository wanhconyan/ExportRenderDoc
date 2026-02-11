###############################################################################
# NSLG Complete Resource Exporter for RenderDoc
# 导出所有资源：纹理、Shader、Mesh、Buffer
###############################################################################
import qrenderdoc as qrd
import os

PLUGIN_VERSION = "2.2.0"

from .texture_exporter import export_all_textures_callback, export_terrain_textures_callback, export_all_textures
from .shader_exporter import export_all_shaders_callback, export_current_shaders_callback, export_all_shaders
from .mesh_exporter import export_all_meshes_callback, export_all_buffers_callback, export_resource_list_callback
from .mesh_exporter import export_all_meshes, export_all_buffers, export_resource_list

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

def export_all_callback(ctx: qrd.CaptureContext, data):
    """一键导出所有资源"""
    open_dir = ctx.Extensions().OpenDirectoryName("选择导出目录", os.path.expanduser("~/Pictures"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        base_dir = os.path.join(open_dir, capture_name)
        
        # 导出纹理
        texture_count = export_all_textures(ctx, controller, os.path.join(base_dir, "textures"))
        # 导出Shader
        shader_count = export_all_shaders(ctx, controller, os.path.join(base_dir, "shaders"))
        # 导出Mesh
        mesh_count = export_all_meshes(ctx, controller, os.path.join(base_dir, "meshes"))
        # 导出Buffer
        buffer_count = export_all_buffers(ctx, controller, os.path.join(base_dir, "buffers"))
        # 导出资源列表
        export_resource_list(ctx, controller, base_dir)
        
        ctx.Extensions().MessageDialog(
            f"一键导出完成！\n\n"
            f"纹理: {texture_count} 张 (TGA+PNG)\n"
            f"Shader: {shader_count} 个\n"
            f"Mesh: {mesh_count} 个\n"
            f"Buffer: {buffer_count} 个\n\n"
            f"保存位置: {base_dir}",
            "导出完成"
        )
    
    ctx.Replay().AsyncInvoke("", do_export)

def show_version_callback(ctx, data):
    """显示插件版本信息"""
    ctx.Extensions().MessageDialog(
        f"NSLG Complete Resource Exporter\n"
        f"Version: {PLUGIN_VERSION}\n\n"
        f"功能:\n"
        f"  - 导出所有纹理 (TGA+PNG+EXR)\n"
        f"  - 导出地形纹理\n"
        f"  - 导出所有Shader\n"
        f"  - 导出所有Mesh (世界空间, 法线修正)\n"
        f"  - 导出所有Buffer\n"
        f"  - 一键导出所有资源\n\n"
        f"更新日志 v2.2.0:\n"
        f"  - 修复 2D/UI 元素导出 NaN/Inf 问题\n\n"
        f"更新日志 v2.1.0:\n"
        f"  - VSIn回退路径导出UV和法线\n\n"
        f"更新日志 v2.0.0:\n"
        f"  - 裁剪空间→世界空间坐标转换\n"
        f"  - 行列主序自动检测与验证\n"
        f"  - OBJ面绕序修正 (CW→CCW)\n"
        f"  - 导出数据量限制防止卡死\n"
        f"  - 导出进度日志\n"
        f"  - OBJ诊断头信息",
        "NSLG Export - About"
    )

def register(version: str, ctx: qrd.CaptureContext):
    print(f"Registering NSLG Complete Resource Exporter v{PLUGIN_VERSION}")
    
    # 一键导出 - 在多个面板注册
    for panel in [qrd.PanelMenu.TextureViewer, qrd.PanelMenu.PipelineStateViewer, qrd.PanelMenu.MeshPreview]:
        ctx.Extensions().RegisterPanelMenu(panel, ["NSLG Export", "*** Export ALL Resources ***"], export_all_callback)
    
    # 纹理导出
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.TextureViewer, ["NSLG Export", "Export All Textures"], export_all_textures_callback)
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.TextureViewer, ["NSLG Export", "Export Terrain Textures"], export_terrain_textures_callback)
    
    # Shader导出
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.PipelineStateViewer, ["NSLG Export", "Export All Shaders"], export_all_shaders_callback)
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.PipelineStateViewer, ["NSLG Export", "Export Current Shaders"], export_current_shaders_callback)
    
    # Mesh导出
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.MeshPreview, ["NSLG Export", "Export All Meshes"], export_all_meshes_callback)
    
    # Buffer导出
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.MeshPreview, ["NSLG Export", "Export All Buffers"], export_all_buffers_callback)
    
    # 资源列表
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.TextureViewer, ["NSLG Export", "Export Resource List"], export_resource_list_callback)
    
    # 版本信息 - 在所有面板注册
    for panel in [qrd.PanelMenu.TextureViewer, qrd.PanelMenu.PipelineStateViewer, qrd.PanelMenu.MeshPreview]:
        ctx.Extensions().RegisterPanelMenu(panel, ["NSLG Export", f"About (v{PLUGIN_VERSION})"], show_version_callback)

def unregister():
    print(f"Unregistering NSLG Complete Resource Exporter v{PLUGIN_VERSION}")
