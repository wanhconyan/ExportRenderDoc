###############################################################################
# Mesh Exporter - 导出原始顶点数据（VSIn）包含UV
# 关键改进：使用VSIn而不是VSOut获取原始顶点数据
###############################################################################
import os
import struct
import renderdoc as rd

def get_format_size(fmt):
    """获取格式的字节大小"""
    comp_type = fmt.compType
    comp_count = fmt.compCount
    comp_byte_width = fmt.compByteWidth
    return comp_count * comp_byte_width

def unpack_vertex_data(data, offset, fmt):
    """根据格式解包顶点数据"""
    comp_count = fmt.compCount
    comp_type = fmt.compType
    comp_byte_width = fmt.compByteWidth
    
    values = []
    for i in range(comp_count):
        pos = offset + i * comp_byte_width
        if pos + comp_byte_width > len(data):
            values.append(0.0)
            continue
            
        if comp_type == rd.CompType.Float:
            if comp_byte_width == 4:
                values.append(struct.unpack_from('f', data, pos)[0])
            elif comp_byte_width == 2:
                # Half float
                values.append(struct.unpack_from('e', data, pos)[0])
        elif comp_type == rd.CompType.UInt:
            if comp_byte_width == 4:
                values.append(struct.unpack_from('I', data, pos)[0])
            elif comp_byte_width == 2:
                values.append(struct.unpack_from('H', data, pos)[0])
            elif comp_byte_width == 1:
                values.append(struct.unpack_from('B', data, pos)[0])
        elif comp_type == rd.CompType.SInt:
            if comp_byte_width == 4:
                values.append(struct.unpack_from('i', data, pos)[0])
            elif comp_byte_width == 2:
                values.append(struct.unpack_from('h', data, pos)[0])
            elif comp_byte_width == 1:
                values.append(struct.unpack_from('b', data, pos)[0])
        elif comp_type == rd.CompType.UNorm:
            if comp_byte_width == 1:
                values.append(struct.unpack_from('B', data, pos)[0] / 255.0)
            elif comp_byte_width == 2:
                values.append(struct.unpack_from('H', data, pos)[0] / 65535.0)
        elif comp_type == rd.CompType.SNorm:
            if comp_byte_width == 1:
                values.append(struct.unpack_from('b', data, pos)[0] / 127.0)
            elif comp_byte_width == 2:
                values.append(struct.unpack_from('h', data, pos)[0] / 32767.0)
        else:
            # 默认尝试float
            if comp_byte_width == 4:
                values.append(struct.unpack_from('f', data, pos)[0])
            else:
                values.append(0.0)
    
    return values

def save_mesh_vsin(controller, action, output_dir, mesh_name):
    """导出DrawCall的原始Mesh数据（VSIn）"""
    try:
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        controller.SetFrameEvent(action.eventId, True)
        state = controller.GetPipelineState()
        
        # 获取顶点输入布局和缓冲区
        attrs = state.GetVertexInputs()
        vbs = state.GetVBuffers()
        ib = state.GetIBuffer()
        
        if not vbs or not attrs:
            return False, None
        
        # 查找各个属性
        pos_attr = None
        normal_attr = None
        uv_attrs = []
        color_attr = None
        tangent_attr = None
        
        for attr in attrs:
            name_lower = attr.name.lower()
            if 'position' in name_lower or name_lower == 'pos' or name_lower.startswith('in_position'):
                pos_attr = attr
            elif 'normal' in name_lower:
                normal_attr = attr
            elif 'texcoord' in name_lower or 'uv' in name_lower:
                uv_attrs.append(attr)
            elif 'color' in name_lower:
                color_attr = attr
            elif 'tangent' in name_lower:
                tangent_attr = attr
        
        # 如果没找到position，使用第一个属性
        if pos_attr is None and len(attrs) > 0:
            pos_attr = attrs[0]
        
        if pos_attr is None:
            return False, None
        
        # 获取顶点缓冲区数据
        vb_data = {}
        for i, vb in enumerate(vbs):
            if vb.resourceId != rd.ResourceId.Null():
                vb_data[i] = controller.GetBufferData(vb.resourceId, vb.byteOffset, 0)
        
        # 获取索引缓冲区数据
        indices = []
        if ib.resourceId != rd.ResourceId.Null():
            ib_data = controller.GetBufferData(ib.resourceId, ib.byteOffset, 0)
            idx_stride = ib.byteStride if ib.byteStride > 0 else 2
            num_indices = min(action.numIndices, len(ib_data) // idx_stride)
            
            for i in range(num_indices):
                offset = i * idx_stride
                if idx_stride == 2:
                    indices.append(struct.unpack_from('H', bytes(ib_data), offset)[0])
                else:
                    indices.append(struct.unpack_from('I', bytes(ib_data), offset)[0])
        
        if not indices:
            return False, None
        
        # 确定需要读取的顶点范围
        max_index = max(indices) if indices else 0
        num_verts = max_index + 1
        
        # 读取顶点数据
        positions = []
        normals = []
        uvs = []
        
        for vi in range(num_verts):
            # 读取位置
            if pos_attr and pos_attr.vertexBuffer in vb_data:
                vb = vbs[pos_attr.vertexBuffer]
                data = vb_data[pos_attr.vertexBuffer]
                offset = vi * vb.byteStride + pos_attr.byteOffset
                if offset + 12 <= len(data):
                    x, y, z = struct.unpack_from('fff', bytes(data), offset)
                    positions.append((x, y, z))
                else:
                    positions.append((0, 0, 0))
            else:
                positions.append((0, 0, 0))
            
            # 读取法线
            if normal_attr and normal_attr.vertexBuffer in vb_data:
                vb = vbs[normal_attr.vertexBuffer]
                data = vb_data[normal_attr.vertexBuffer]
                offset = vi * vb.byteStride + normal_attr.byteOffset
                vals = unpack_vertex_data(bytes(data), offset, normal_attr.format)
                if len(vals) >= 3:
                    normals.append((vals[0], vals[1], vals[2]))
                else:
                    normals.append((0, 1, 0))
            else:
                normals.append((0, 1, 0))
            
            # 读取UV
            if uv_attrs and uv_attrs[0].vertexBuffer in vb_data:
                uv_attr = uv_attrs[0]
                vb = vbs[uv_attr.vertexBuffer]
                data = vb_data[uv_attr.vertexBuffer]
                offset = vi * vb.byteStride + uv_attr.byteOffset
                vals = unpack_vertex_data(bytes(data), offset, uv_attr.format)
                if len(vals) >= 2:
                    uvs.append((vals[0], vals[1]))
                else:
                    uvs.append((0, 0))
            else:
                uvs.append(None)
        
        # 如果没有UV，根据位置生成
        if not uvs or all(uv is None for uv in uvs):
            if positions:
                min_x = min(p[0] for p in positions)
                max_x = max(p[0] for p in positions)
                min_z = min(p[2] for p in positions)
                max_z = max(p[2] for p in positions)
                range_x = max_x - min_x if max_x > min_x else 1
                range_z = max_z - min_z if max_z > min_z else 1
                uvs = [((p[0] - min_x) / range_x, (p[2] - min_z) / range_z) for p in positions]
        
        # 写入OBJ文件
        out_path = os.path.join(output_dir, f"{mesh_name}.obj")
        with open(out_path, 'w') as f:
            f.write(f"# Exported from RenderDoc (VSIn - Original Data)\n")
            f.write(f"# Event ID: {action.eventId}\n")
            f.write(f"# Vertices: {len(positions)}\n")
            f.write(f"# Indices: {len(indices)}\n")
            f.write(f"# Attributes: {[a.name for a in attrs]}\n\n")
            
            # 写入顶点
            for p in positions:
                f.write(f"v {p[0]} {p[1]} {p[2]}\n")
            f.write("\n")
            
            # 写入UV
            for uv in uvs:
                if uv:
                    f.write(f"vt {uv[0]} {uv[1]}\n")
                else:
                    f.write("vt 0 0\n")
            f.write("\n")
            
            # 写入法线
            for n in normals:
                f.write(f"vn {n[0]} {n[1]} {n[2]}\n")
            f.write("\n")
            
            # 写入面
            for i in range(0, len(indices), 3):
                if i + 2 < len(indices):
                    i0, i1, i2 = indices[i], indices[i+1], indices[i+2]
                    f.write(f"f {i0+1}/{i0+1}/{i0+1} {i1+1}/{i1+1}/{i1+1} {i2+1}/{i2+1}/{i2+1}\n")
        
        return True, out_path
        
    except Exception as e:
        print(f"Error exporting mesh: {e}")
        import traceback
        traceback.print_exc()
        return False, None

def export_all_meshes_vsin(ctx, controller, output_dir):
    """导出所有DrawCall的原始Mesh"""
    exported_count = 0
    actions = controller.GetRootActions()
    
    def process_actions(action_list):
        nonlocal exported_count
        for action in action_list:
            if action.flags & rd.ActionFlags.Drawcall:
                if action.numIndices > 0:
                    mesh_name = f"mesh_event{action.eventId}"
                    success, path = save_mesh_vsin(controller, action, output_dir, mesh_name)
                    if success:
                        exported_count += 1
                        print(f"Exported: {mesh_name}")
            
            if hasattr(action, 'children') and action.children:
                process_actions(action.children)
    
    process_actions(actions)
    return exported_count

# RenderDoc回调
def export_meshes_vsin_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        from datetime import datetime
        capture_name = os.path.splitext(os.path.basename(ctx.GetCaptureFilename()))[0]
        output_dir = os.path.join(open_dir, f"{capture_name}_meshes_vsin")
        count = export_all_meshes_vsin(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 个Mesh（原始数据）\n保存位置: {output_dir}", "导出原始Mesh")
    
    ctx.Replay().AsyncInvoke("", do_export)
