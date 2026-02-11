"""
Advanced Mesh Exporter for RenderDoc - 导出VSIn原始顶点数据（包含UV）
这个脚本需要在RenderDoc的Python环境中运行

关键改进：使用VSIn而不是VSOut来获取原始顶点数据
"""
import os
import struct
import renderdoc as rd

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

def save_mesh_with_uv(controller, action, output_dir, mesh_name):
    """导出单个DrawCall的Mesh为OBJ格式，包含UV坐标"""
    try:
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        controller.SetFrameEvent(action.eventId, True)
        state = controller.GetPipelineState()
        
        # 获取顶点输入布局
        attrs = state.GetVertexInputs()
        vbs = state.GetVBuffers()
        ib = state.GetIBuffer()
        
        if not vbs or not attrs:
            return False, None
        
        # 查找各个属性
        pos_attr = None
        normal_attr = None
        uv_attr = None
        uv2_attr = None
        
        for attr in attrs:
            name_lower = attr.name.lower()
            if 'position' in name_lower or 'pos' in name_lower:
                pos_attr = attr
            elif 'normal' in name_lower:
                normal_attr = attr
            elif 'texcoord' in name_lower or 'uv' in name_lower:
                if uv_attr is None:
                    uv_attr = attr
                else:
                    uv2_attr = attr
        
        # 如果没找到position，使用第一个属性
        if pos_attr is None and len(attrs) > 0:
            pos_attr = attrs[0]
        
        if pos_attr is None:
            return False, None
        
        # 获取VSIn数据（原始顶点数据）
        vsin = controller.GetPostVSData(0, 0, rd.MeshDataStage.VSIn)
        
        if vsin.numIndices == 0:
            # 回退到VSOut
            vsin = controller.GetPostVSData(0, 0, rd.MeshDataStage.VSOut)
            if vsin.numIndices == 0:
                return False, None
        
        # 获取顶点和索引数据
        vertex_data = controller.GetBufferData(vsin.vertexResourceId, vsin.vertexByteOffset, 0)
        indices_data = controller.GetBufferData(vsin.indexResourceId, vsin.indexByteOffset, 0)
        
        stride = vsin.vertexByteStride
        num_verts = len(vertex_data) // stride if stride > 0 else 0
        
        out_path = os.path.join(output_dir, f"{mesh_name}.obj")
        
        with open(out_path, 'w') as f:
            f.write(f"# Exported from RenderDoc (VSIn data)\n")
            f.write(f"# Event ID: {action.eventId}\n")
            f.write(f"# Vertices: {num_verts}\n")
            f.write(f"# Stride: {stride} bytes\n")
            f.write(f"# Attributes: {[a.name for a in attrs]}\n\n")
            
            positions = []
            normals = []
            uvs = []
            
            # 解析顶点数据
            for i in range(min(num_verts, 65536)):
                base_offset = i * stride
                
                # 读取位置
                if pos_attr:
                    pos_offset = base_offset + pos_attr.byteOffset
                    if pos_offset + 12 <= len(vertex_data):
                        x, y, z = struct.unpack_from('fff', bytes(vertex_data), pos_offset)
                        positions.append((x, y, z))
                        f.write(f"v {x} {y} {z}\n")
                
                # 读取UV
                if uv_attr:
                    uv_offset = base_offset + uv_attr.byteOffset
                    if uv_offset + 8 <= len(vertex_data):
                        u, v = struct.unpack_from('ff', bytes(vertex_data), uv_offset)
                        uvs.append((u, v))
                
                # 读取法线
                if normal_attr:
                    norm_offset = base_offset + normal_attr.byteOffset
                    if norm_offset + 12 <= len(vertex_data):
                        nx, ny, nz = struct.unpack_from('fff', bytes(vertex_data), norm_offset)
                        normals.append((nx, ny, nz))
            
            f.write("\n")
            
            # 写入UV
            if uvs:
                for u, v in uvs:
                    f.write(f"vt {u} {v}\n")
            else:
                # 如果没有UV，根据位置生成
                if positions:
                    min_x = min(p[0] for p in positions)
                    max_x = max(p[0] for p in positions)
                    min_z = min(p[2] for p in positions)
                    max_z = max(p[2] for p in positions)
                    range_x = max_x - min_x if max_x > min_x else 1
                    range_z = max_z - min_z if max_z > min_z else 1
                    for p in positions:
                        u = (p[0] - min_x) / range_x
                        v = (p[2] - min_z) / range_z
                        f.write(f"vt {u} {v}\n")
                        uvs.append((u, v))
            
            f.write("\n")
            
            # 写入法线
            if normals:
                for nx, ny, nz in normals:
                    f.write(f"vn {nx} {ny} {nz}\n")
            
            f.write("\n")
            
            # 写入面
            if vsin.topology == rd.Topology.TriangleList:
                idx_stride = vsin.indexByteStride
                num_indices = len(indices_data) // idx_stride if idx_stride > 0 else 0
                
                for i in range(0, min(num_indices, 65536), 3):
                    if idx_stride == 2:
                        fmt = 'HHH'
                    else:
                        fmt = 'III'
                    
                    offset = i * idx_stride
                    if offset + idx_stride * 3 <= len(indices_data):
                        i0, i1, i2 = struct.unpack_from(fmt, bytes(indices_data), offset)
                        if normals:
                            f.write(f"f {i0+1}/{i0+1}/{i0+1} {i1+1}/{i1+1}/{i1+1} {i2+1}/{i2+1}/{i2+1}\n")
                        elif uvs:
                            f.write(f"f {i0+1}/{i0+1} {i1+1}/{i1+1} {i2+1}/{i2+1}\n")
                        else:
                            f.write(f"f {i0+1} {i1+1} {i2+1}\n")
        
        return True, out_path
        
    except Exception as e:
        print(f"Error exporting mesh: {e}")
        import traceback
        traceback.print_exc()
        return False, None

def export_all_meshes_with_uv(ctx, controller, output_dir):
    """导出所有DrawCall的Mesh（包含UV）"""
    exported_count = 0
    actions = controller.GetRootActions()
    
    def process_actions(action_list):
        nonlocal exported_count
        for action in action_list:
            if action.flags & rd.ActionFlags.Drawcall:
                if action.numIndices > 0:
                    mesh_name = f"mesh_event{action.eventId}"
                    success, _ = save_mesh_with_uv(controller, action, output_dir, mesh_name)
                    if success:
                        exported_count += 1
                        print(f"Exported mesh with UV: {mesh_name}")
            
            if hasattr(action, 'children') and action.children:
                process_actions(action.children)
    
    process_actions(actions)
    return exported_count

# RenderDoc回调函数
def export_meshes_with_uv_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择Mesh导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_meshes_uv")
        count = export_all_meshes_with_uv(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 个Mesh（含UV）\n保存位置: {output_dir}", "导出Mesh")
    
    ctx.Replay().AsyncInvoke("", do_export)
