###############################################################################
# Texture Exporter Module
# 导出纹理资源 - 同时导出 TGA 和 PNG 格式
###############################################################################
import os
import renderdoc as rd

# 输入资源类型常量
INPUT_RESOURCE_USAGES = [
    rd.ResourceUsage.VS_Resource,
    rd.ResourceUsage.PS_Resource,
    rd.ResourceUsage.CS_Resource,
    rd.ResourceUsage.HS_Resource,
    rd.ResourceUsage.DS_Resource,
    rd.ResourceUsage.GS_Resource,
    rd.ResourceUsage.All_Resource,
]

# 地形相关纹理关键词
TERRAIN_KEYWORDS = [
    'terrain', 'height', 'grass', 'rock', 'river', 'flow', 'baked',
    'diffuse', 'normal', 'splat', 'blend', 'ground', 'land', 'mountain',
    'cliff', 'sand', 'dirt', 'mud', 'snow', 'water', 'foam', 'shore'
]

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

def is_renderbuffer(texture):
    """判断是否为渲染缓冲区"""
    if texture is None:
        return False
    flags = texture.creationFlags
    return (flags & rd.TextureCategory.ColorTarget) != 0 or (flags & rd.TextureCategory.DepthTarget) != 0

def save_texture_single_format(controller, texsave, folder_path, filename, texture, file_type, ext):
    """保存单个格式的纹理"""
    texsave.destType = file_type
    saved_files = []
    
    if texture.arraysize > 1 or texture.depth > 1:
        if texture.cubemap:
            faces = ["X+", "X-", "Y+", "Y-", "Z+", "Z-"]
            for i in range(min(texture.arraysize, 6)):
                texsave.slice.sliceIndex = i
                out_path = os.path.join(folder_path, f"{filename}_{faces[i]}{ext}")
                controller.SaveTexture(texsave, out_path)
                saved_files.append(out_path)
        else:
            slice_count = max(texture.arraysize, texture.depth)
            for i in range(slice_count):
                texsave.slice.sliceIndex = i
                out_path = os.path.join(folder_path, f"{filename}_slice{i}{ext}")
                controller.SaveTexture(texsave, out_path)
                saved_files.append(out_path)
    else:
        texsave.slice.sliceIndex = 0
        out_path = os.path.join(folder_path, f"{filename}{ext}")
        controller.SaveTexture(texsave, out_path)
        saved_files.append(out_path)
    
    return saved_files

def save_texture(ctx, controller, resource_id, folder_path, tex_name="", export_renderbuffer=False):
    """保存单个纹理 - 同时导出 TGA 和 PNG 格式"""
    texsave = rd.TextureSave()
    texsave.resourceId = resource_id
    
    if texsave.resourceId == rd.ResourceId.Null():
        return False, None
    
    try:
        texture = ctx.GetTexture(resource_id)
        resource_desc = ctx.GetResource(resource_id)
    except:
        return False, None
    
    if not export_renderbuffer and is_renderbuffer(texture):
        return False, None
    
    if texture.width <= 4 and texture.height <= 4:
        return False, None
    
    # 确定文件名
    if tex_name:
        filename = tex_name
    elif resource_desc and resource_desc.name:
        filename = resource_desc.name.replace('/', '_').replace('\\', '_')
    else:
        filename = str(int(resource_id))
    
    # 设置保存参数
    texsave.mip = 0
    texsave.slice.depth = 0
    texsave.alpha = rd.AlphaMapping.Preserve
    
    saved_files = []
    
    # 浮点纹理导出 EXR
    if texture.format.compType == rd.CompType.Float:
        exr_folder = os.path.join(folder_path, "exr")
        if not os.path.exists(exr_folder):
            os.makedirs(exr_folder)
        saved_files.extend(save_texture_single_format(
            controller, texsave, exr_folder, filename, texture, rd.FileType.EXR, ".exr"
        ))
    else:
        # 普通纹理同时导出 TGA 和 PNG
        tga_folder = os.path.join(folder_path, "tga")
        png_folder = os.path.join(folder_path, "png")
        
        if not os.path.exists(tga_folder):
            os.makedirs(tga_folder)
        if not os.path.exists(png_folder):
            os.makedirs(png_folder)
        
        # 导出 TGA
        saved_files.extend(save_texture_single_format(
            controller, texsave, tga_folder, filename, texture, rd.FileType.TGA, ".tga"
        ))
        # 导出 PNG
        saved_files.extend(save_texture_single_format(
            controller, texsave, png_folder, filename, texture, rd.FileType.PNG, ".png"
        ))
    
    return True, saved_files

def export_all_textures(ctx, controller, output_dir):
    """导出所有纹理"""
    resources = controller.GetResources()
    exported_count = 0
    exported_ids = set()
    
    for res in resources:
        if res.type != rd.ResourceType.Texture:
            continue
        if res.resourceId in exported_ids:
            continue
        
        usages = controller.GetUsage(res.resourceId)
        is_input = any(u.usage in INPUT_RESOURCE_USAGES for u in usages)
        if not is_input:
            continue
        
        tex_name = res.name if res.name else str(int(res.resourceId))
        tex_name = tex_name.replace('/', '_').replace('\\', '_').replace(':', '_')
        
        success, _ = save_texture(ctx, controller, res.resourceId, output_dir, tex_name)
        if success:
            exported_count += 1
            exported_ids.add(res.resourceId)
            print(f"Exported: {tex_name}")
    
    return exported_count

def export_terrain_textures(ctx, controller, output_dir):
    """导出地形相关纹理"""
    resources = controller.GetResources()
    exported_count = 0
    exported_ids = set()
    
    for res in resources:
        if res.type != rd.ResourceType.Texture:
            continue
        if res.resourceId in exported_ids:
            continue
        
        name_lower = res.name.lower() if res.name else ""
        is_terrain = any(kw in name_lower for kw in TERRAIN_KEYWORDS)
        if not is_terrain:
            continue
        
        tex_name = res.name if res.name else str(int(res.resourceId))
        tex_name = tex_name.replace('/', '_').replace('\\', '_').replace(':', '_')
        
        success, _ = save_texture(ctx, controller, res.resourceId, output_dir, tex_name, export_renderbuffer=True)
        if success:
            exported_count += 1
            exported_ids.add(res.resourceId)
            print(f"Exported terrain texture: {tex_name}")
    
    return exported_count

# ============ Callback Functions ============

def export_all_textures_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择纹理导出目录", os.path.expanduser("~/Pictures"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_textures")
        count = export_all_textures(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(
            f"导出完成！\n共导出 {count} 张纹理 (TGA + PNG)\n保存位置: {output_dir}", "导出纹理"
        )
    ctx.Replay().AsyncInvoke("", do_export)

def export_terrain_textures_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择地形纹理导出目录", os.path.expanduser("~/Pictures"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_terrain_textures")
        count = export_terrain_textures(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(
            f"导出完成！\n共导出 {count} 张地形纹理 (TGA + PNG)\n保存位置: {output_dir}", "导出地形纹理"
        )
    ctx.Replay().AsyncInvoke("", do_export)
