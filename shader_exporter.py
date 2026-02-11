###############################################################################
# Shader Exporter Module
# 导出着色器资源
###############################################################################
import os
import renderdoc as rd

# Shader阶段名称映射
SHADER_STAGE_NAMES = {
    rd.ShaderStage.Vertex: "VS",
    rd.ShaderStage.Hull: "HS",
    rd.ShaderStage.Domain: "DS",
    rd.ShaderStage.Geometry: "GS",
    rd.ShaderStage.Pixel: "PS",
    rd.ShaderStage.Compute: "CS",
}

# 地形相关Shader关键词
TERRAIN_SHADER_KEYWORDS = [
    'terrain', 'height', 'grass', 'rock', 'river', 'flow', 'baked',
    'splat', 'blend', 'ground', 'land', 'mountain', 'idmap', 'water'
]

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

def save_shader(controller, shader_refl, stage_name, output_dir, shader_name=""):
    """保存单个着色器"""
    if shader_refl is None:
        return False, None
    
    # 创建输出目录
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    # 确定文件名
    if shader_name:
        filename = f"{shader_name}_{stage_name}"
    else:
        filename = f"shader_{stage_name}"
    
    filename = filename.replace('/', '_').replace('\\', '_').replace(':', '_')
    
    saved_files = []
    
    # 导出反编译的着色器代码 (HLSL/GLSL)
    try:
        # 获取着色器的反编译代码
        disasm = controller.DisassembleShader(
            shader_refl.resourceId, 
            shader_refl, 
            ""  # 空字符串表示使用默认反编译器
        )
        
        if disasm:
            hlsl_path = os.path.join(output_dir, f"{filename}.hlsl")
            with open(hlsl_path, 'w', encoding='utf-8') as f:
                f.write(disasm)
            saved_files.append(hlsl_path)
            print(f"Saved shader: {hlsl_path}")
    except Exception as e:
        print(f"Failed to disassemble shader: {e}")
    
    # 导出原始字节码
    try:
        # 尝试获取着色器的原始字节码
        shader_bytes = controller.GetShaderBlob(shader_refl.resourceId)
        if shader_bytes and len(shader_bytes) > 0:
            # 根据图形API确定扩展名
            ext = ".spv"  # 默认SPIR-V
            if hasattr(shader_refl, 'encoding'):
                if shader_refl.encoding == rd.ShaderEncoding.DXBC:
                    ext = ".dxbc"
                elif shader_refl.encoding == rd.ShaderEncoding.DXIL:
                    ext = ".dxil"
                elif shader_refl.encoding == rd.ShaderEncoding.GLSL:
                    ext = ".glsl"
            
            blob_path = os.path.join(output_dir, f"{filename}{ext}")
            with open(blob_path, 'wb') as f:
                f.write(bytes(shader_bytes))
            saved_files.append(blob_path)
            print(f"Saved shader blob: {blob_path}")
    except Exception as e:
        print(f"Failed to save shader blob: {e}")
    
    return len(saved_files) > 0, saved_files

def export_draw_shaders(ctx, controller, event_id, output_dir):
    """导出指定DrawCall的所有着色器"""
    controller.SetFrameEvent(event_id, True)
    state = controller.GetPipelineState()
    
    exported_count = 0
    shader_info = []
    
    # 遍历所有着色器阶段
    for stage, stage_name in SHADER_STAGE_NAMES.items():
        try:
            shader_refl = state.GetShaderReflection(stage)
            if shader_refl is None:
                continue
            
            # 获取着色器名称
            shader_name = ""
            if hasattr(shader_refl, 'debugInfo') and shader_refl.debugInfo:
                if hasattr(shader_refl.debugInfo, 'files') and shader_refl.debugInfo.files:
                    shader_name = get_filename_without_extension(shader_refl.debugInfo.files[0].filename)
            
            if not shader_name:
                shader_name = f"event{event_id}"
            
            success, files = save_shader(controller, shader_refl, stage_name, output_dir, shader_name)
            if success:
                exported_count += 1
                shader_info.append({
                    'stage': stage_name,
                    'name': shader_name,
                    'files': files
                })
        except Exception as e:
            print(f"Error exporting {stage_name} shader: {e}")
    
    return exported_count, shader_info

def export_all_shaders(ctx, controller, output_dir):
    """导出所有DrawCall的着色器"""
    exported_shaders = set()  # 用于去重
    exported_count = 0
    
    # 获取所有Actions
    actions = controller.GetRootActions()
    
    def process_actions(action_list):
        nonlocal exported_count
        
        for action in action_list:
            # 只处理DrawCall
            if action.flags & rd.ActionFlags.Drawcall:
                try:
                    controller.SetFrameEvent(action.eventId, True)
                    state = controller.GetPipelineState()
                    
                    for stage, stage_name in SHADER_STAGE_NAMES.items():
                        try:
                            shader_refl = state.GetShaderReflection(stage)
                            if shader_refl is None:
                                continue
                            
                            # 使用resourceId去重
                            shader_key = (int(shader_refl.resourceId), stage)
                            if shader_key in exported_shaders:
                                continue
                            
                            # 获取着色器名称
                            shader_name = ""
                            if hasattr(shader_refl, 'debugInfo') and shader_refl.debugInfo:
                                if hasattr(shader_refl.debugInfo, 'files') and shader_refl.debugInfo.files:
                                    shader_name = get_filename_without_extension(
                                        shader_refl.debugInfo.files[0].filename
                                    )
                            
                            if not shader_name:
                                shader_name = f"shader_{int(shader_refl.resourceId)}"
                            
                            success, _ = save_shader(controller, shader_refl, stage_name, output_dir, shader_name)
                            if success:
                                exported_count += 1
                                exported_shaders.add(shader_key)
                        except:
                            pass
                except:
                    pass
            
            # 递归处理子Actions
            if hasattr(action, 'children') and action.children:
                process_actions(action.children)
    
    process_actions(actions)
    return exported_count

# ============ Callback Functions ============

def export_all_shaders_callback(ctx, data):
    """导出所有着色器的回调"""
    open_dir = ctx.Extensions().OpenDirectoryName(
        "选择Shader导出目录", os.path.expanduser("~/Documents")
    )
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_shaders")
        
        count = export_all_shaders(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(
            f"导出完成！\n共导出 {count} 个着色器\n保存位置: {output_dir}",
            "导出Shader"
        )
    
    ctx.Replay().AsyncInvoke("", do_export)

def export_current_shaders_callback(ctx, data):
    """导出当前DrawCall着色器的回调"""
    open_dir = ctx.Extensions().OpenDirectoryName(
        "选择Shader导出目录", os.path.expanduser("~/Documents")
    )
    if not open_dir:
        return
    
    def do_export(controller):
        event_id = ctx.CurSelectedEvent()
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_shaders", f"event_{event_id}")
        
        count, info = export_draw_shaders(ctx, controller, event_id, output_dir)
        
        info_str = "\n".join([f"- {s['stage']}: {s['name']}" for s in info])
        ctx.Extensions().MessageDialog(
            f"导出完成！\n共导出 {count} 个着色器\n\n{info_str}\n\n保存位置: {output_dir}",
            "导出当前DrawCall Shader"
        )
    
    ctx.Replay().AsyncInvoke("", do_export)
