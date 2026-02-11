###############################################################################
# NSLG Complete Resource Exporter for RenderDoc
# 导出所有资源：纹理、Shader、Mesh（原始数据）、Buffer
# 支持物体空间→世界空间转换
###############################################################################
import qrenderdoc as qrd
import renderdoc as rd
import os
import struct
from .matrix_utils import extract_world_matrix, object_to_world
from .mesh_exporter import _get_front_ccw

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

###############################################################################
# Mesh导出 - 使用VSIn获取原始顶点数据
###############################################################################

def unpack_data(data, offset, fmt):
    """根据格式解包数据"""
    comp_count = fmt.compCount
    comp_type = fmt.compType
    comp_byte_width = fmt.compByteWidth
    
    values = []
    for i in range(comp_count):
        pos = offset + i * comp_byte_width
        if pos + comp_byte_width > len(data):
            values.append(0.0)
            continue
        
        try:
            if comp_type == rd.CompType.Float:
                if comp_byte_width == 4:
                    values.append(struct.unpack_from('f', data, pos)[0])
                elif comp_byte_width == 2:
                    values.append(struct.unpack_from('e', data, pos)[0])
            elif comp_type == rd.CompType.UInt:
                if comp_byte_width == 4:
                    values.append(float(struct.unpack_from('I', data, pos)[0]))
                elif comp_byte_width == 2:
                    values.append(float(struct.unpack_from('H', data, pos)[0]))
                elif comp_byte_width == 1:
                    values.append(float(struct.unpack_from('B', data, pos)[0]))
            elif comp_type == rd.CompType.SInt:
                if comp_byte_width == 4:
                    values.append(float(struct.unpack_from('i', data, pos)[0]))
                elif comp_byte_width == 2:
                    values.append(float(struct.unpack_from('h', data, pos)[0]))
                elif comp_byte_width == 1:
                    values.append(float(struct.unpack_from('b', data, pos)[0]))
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
                if comp_byte_width == 4:
                    values.append(struct.unpack_from('f', data, pos)[0])
                else:
                    values.append(0.0)
        except:
            values.append(0.0)
    
    return values

def export_mesh_vsin(controller, action, output_dir, mesh_name):
    """导出单个DrawCall的原始Mesh数据"""
    try:
        controller.SetFrameEvent(action.eventId, True)
        state = controller.GetPipelineState()
        
        attrs = state.GetVertexInputs()
        vbs = state.GetVBuffers()
        ib = state.GetIBuffer()
        
        if not vbs or not attrs:
            return False
        
        # 查找属性
        pos_attr = None
        normal_attr = None
        uv_attrs = []
        
        for attr in attrs:
            name = attr.name.lower()
            if 'position' in name or name == 'pos' or name.startswith('in_pos'):
                pos_attr = attr
            elif 'normal' in name:
                normal_attr = attr
            elif 'texcoord' in name or 'uv' in name:
                uv_attrs.append(attr)
        
        if pos_attr is None and attrs:
            pos_attr = attrs[0]
        if pos_attr is None:
            return False
        
        # 读取顶点缓冲区
        vb_data = {}
        for i, vb in enumerate(vbs):
            if vb.resourceId != rd.ResourceId.Null():
                vb_data[i] = bytes(controller.GetBufferData(vb.resourceId, vb.byteOffset, 0))
        
        # 读取索引
        indices = []
        if ib.resourceId != rd.ResourceId.Null():
            ib_data = bytes(controller.GetBufferData(ib.resourceId, ib.byteOffset, 0))
            idx_stride = ib.byteStride if ib.byteStride > 0 else 2
            num_idx = min(action.numIndices, len(ib_data) // idx_stride)
            
            for i in range(num_idx):
                off = i * idx_stride
                if idx_stride == 2:
                    indices.append(struct.unpack_from('H', ib_data, off)[0])
                else:
                    indices.append(struct.unpack_from('I', ib_data, off)[0])
        
        if not indices:
            return False
        
        max_idx = max(indices)
        num_verts = max_idx + 1
        
        # 尝试提取World矩阵，将物体空间转换为世界空间
        world_mat, wmat_name = extract_world_matrix(controller, state)
        if world_mat:
            print(f"[nslg_exporter] Using World matrix '{wmat_name}' for event {action.eventId}")
        
        # 读取顶点数据
        positions = []
        normals = []
        uvs = []
        
        for vi in range(num_verts):
            # Position
            if pos_attr and pos_attr.vertexBuffer in vb_data:
                vb = vbs[pos_attr.vertexBuffer]
                data = vb_data[pos_attr.vertexBuffer]
                off = vi * vb.byteStride + pos_attr.byteOffset
                if off + 12 <= len(data):
                    x, y, z = struct.unpack_from('fff', data, off)
                    if world_mat:
                        x, y, z = object_to_world(x, y, z, world_mat)
                    positions.append((x, y, z))
                else:
                    positions.append((0, 0, 0))
            else:
                positions.append((0, 0, 0))
            
            # Normal
            if normal_attr and normal_attr.vertexBuffer in vb_data:
                vb = vbs[normal_attr.vertexBuffer]
                data = vb_data[normal_attr.vertexBuffer]
                off = vi * vb.byteStride + normal_attr.byteOffset
                vals = unpack_data(data, off, normal_attr.format)
                normals.append((vals[0], vals[1], vals[2]) if len(vals) >= 3 else (0, 1, 0))
            else:
                normals.append((0, 1, 0))
            
            # UV
            if uv_attrs and uv_attrs[0].vertexBuffer in vb_data:
                uv_attr = uv_attrs[0]
                vb = vbs[uv_attr.vertexBuffer]
                data = vb_data[uv_attr.vertexBuffer]
                off = vi * vb.byteStride + uv_attr.byteOffset
                vals = unpack_data(data, off, uv_attr.format)
                uvs.append((vals[0], vals[1]) if len(vals) >= 2 else (0, 0))
            else:
                uvs.append(None)
        
        # 生成UV（如果没有）
        if not uvs or all(uv is None for uv in uvs):
            if positions:
                xs = [p[0] for p in positions]
                zs = [p[2] for p in positions]
                min_x, max_x = min(xs), max(xs)
                min_z, max_z = min(zs), max(zs)
                rx = max_x - min_x if max_x > min_x else 1
                rz = max_z - min_z if max_z > min_z else 1
                uvs = [((p[0]-min_x)/rx, (p[2]-min_z)/rz) for p in positions]
        
        # 计算法线（如果没有）
        if not normals or all(n == (0, 1, 0) for n in normals):
            normals = [[0.0, 0.0, 0.0] for _ in positions]
            for i in range(0, len(indices), 3):
                if i + 2 < len(indices):
                    i0, i1, i2 = indices[i], indices[i+1], indices[i+2]
                    if i0 < len(positions) and i1 < len(positions) and i2 < len(positions):
                        v0, v1, v2 = positions[i0], positions[i1], positions[i2]
                        e1 = (v1[0]-v0[0], v1[1]-v0[1], v1[2]-v0[2])
                        e2 = (v2[0]-v0[0], v2[1]-v0[1], v2[2]-v0[2])
                        nx = e1[1]*e2[2] - e1[2]*e2[1]
                        ny = e1[2]*e2[0] - e1[0]*e2[2]
                        nz = e1[0]*e2[1] - e1[1]*e2[0]
                        for idx in [i0, i1, i2]:
                            normals[idx][0] += nx
                            normals[idx][1] += ny
                            normals[idx][2] += nz
            
            import math
            for i in range(len(normals)):
                n = normals[i]
                l = math.sqrt(n[0]**2 + n[1]**2 + n[2]**2)
                if l > 0.0001:
                    normals[i] = (n[0]/l, n[1]/l, n[2]/l)
                else:
                    normals[i] = (0, 1, 0)
        
        # 检测面绕序
        front_ccw = _get_front_ccw(controller)
        flip_winding = not front_ccw  # CW前面需要翻转为CCW给OBJ

        # 写入OBJ
        space_label = f"World (via '{wmat_name}')" if world_mat else "Object"
        out_path = os.path.join(output_dir, f"{mesh_name}.obj")
        with open(out_path, 'w') as f:
            f.write(f"# Exported from RenderDoc (Original VSIn Data)\n")
            f.write(f"# Event: {action.eventId}, Verts: {len(positions)}, Faces: {len(indices)//3}\n")
            f.write(f"# Space: {space_label}\n")
            f.write(f"# frontCCW: {front_ccw}, winding_flipped: {flip_winding}\n\n")
            
            for p in positions:
                f.write(f"v {p[0]} {p[1]} {p[2]}\n")
            f.write("\n")
            
            for uv in uvs:
                if uv:
                    f.write(f"vt {uv[0]} {uv[1]}\n")
                else:
                    f.write("vt 0 0\n")
            f.write("\n")
            
            for n in normals:
                f.write(f"vn {n[0]} {n[1]} {n[2]}\n")
            f.write("\n")
            
            for i in range(0, len(indices), 3):
                if i + 2 < len(indices):
                    i0, i1, i2 = indices[i]+1, indices[i+1]+1, indices[i+2]+1
                    if flip_winding:
                        f.write(f"f {i0}/{i0}/{i0} {i2}/{i2}/{i2} {i1}/{i1}/{i1}\n")
                    else:
                        f.write(f"f {i0}/{i0}/{i0} {i1}/{i1}/{i1} {i2}/{i2}/{i2}\n")
        
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False

def export_all_meshes_vsin(controller, output_dir):
    """导出所有DrawCall的原始Mesh"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    exported = 0
    actions = controller.GetRootActions()
    
    def process(action_list):
        nonlocal exported
        for action in action_list:
            if action.flags & rd.ActionFlags.Drawcall and action.numIndices > 0:
                name = f"mesh_event{action.eventId}"
                if export_mesh_vsin(controller, action, output_dir, name):
                    exported += 1
                    print(f"Exported: {name}")
            if hasattr(action, 'children') and action.children:
                process(action.children)
    
    process(actions)
    return exported

###############################################################################
# 纹理导出
###############################################################################

def export_all_textures(controller, output_dir):
    """导出所有纹理"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    exported = 0
    
    for res in resources:
        if res.type != rd.ResourceType.Texture:
            continue
        try:
            tex_save = rd.TextureSave()
            tex_save.resourceId = res.resourceId
            tex_save.mip = 0
            tex_save.slice.sliceIndex = 0
            tex_save.alpha = rd.AlphaMapping.Preserve
            tex_save.destType = rd.FileType.PNG
            
            name = res.name if res.name else str(int(res.resourceId))
            name = name.replace('/', '_').replace('\\', '_').replace(':', '_')
            out_path = os.path.join(output_dir, f"{name}.png")
            
            controller.SaveTexture(tex_save, out_path)
            exported += 1
            print(f"Exported texture: {name}")
        except Exception as e:
            print(f"Error exporting texture {res.name}: {e}")
    
    return exported

###############################################################################
# Shader导出
###############################################################################

def export_all_shaders(controller, output_dir):
    """导出所有Shader"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    exported = 0
    
    for res in resources:
        if res.type != rd.ResourceType.Shader:
            continue
        try:
            shader = controller.GetShader(controller.GetPipelineState().GetGraphicsPipelineObject(), res.resourceId, rd.ShaderEntryPoint())
            if shader:
                name = res.name if res.name else f"shader_{int(res.resourceId)}"
                name = name.replace('/', '_').replace('\\', '_').replace(':', '_')
                
                # 尝试获取反汇编
                try:
                    disasm = controller.DisassembleShader(controller.GetPipelineState().GetGraphicsPipelineObject(), shader, "")
                    if disasm:
                        out_path = os.path.join(output_dir, f"{name}.hlsl")
                        with open(out_path, 'w', encoding='utf-8') as f:
                            f.write(disasm)
                        exported += 1
                except:
                    pass
        except:
            pass
    
    return exported

###############################################################################
# Buffer导出
###############################################################################

def export_all_buffers(controller, output_dir):
    """导出所有Buffer"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    exported = 0
    
    for res in resources:
        if res.type != rd.ResourceType.Buffer:
            continue
        try:
            data = controller.GetBufferData(res.resourceId, 0, 0)
            if len(data) == 0:
                continue
            
            name = res.name if res.name else f"buffer_{int(res.resourceId)}"
            name = name.replace('/', '_').replace('\\', '_').replace(':', '_')
            out_path = os.path.join(output_dir, f"{name}.bin")
            
            with open(out_path, 'wb') as f:
                f.write(bytes(data))
            exported += 1
        except:
            pass
    
    return exported

###############################################################################
# 资源列表
###############################################################################

def export_resource_list(controller, output_dir):
    """导出资源列表"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    out_path = os.path.join(output_dir, "resource_list.txt")
    
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("RenderDoc Resource List\n")
        f.write("=" * 80 + "\n\n")
        
        by_type = {}
        for res in resources:
            type_name = str(res.type).replace('ResourceType.', '')
            if type_name not in by_type:
                by_type[type_name] = []
            by_type[type_name].append(res)
        
        for type_name, res_list in sorted(by_type.items()):
            f.write(f"\n[{type_name}] ({len(res_list)} items)\n")
            f.write("-" * 40 + "\n")
            for res in res_list:
                f.write(f"  ID: {int(res.resourceId):8d}  Name: {res.name}\n")
    
    return out_path

###############################################################################
# 回调函数
###############################################################################

def export_meshes_callback(ctx, data):
    """导出所有Mesh（原始数据）"""
    open_dir = ctx.Extensions().OpenDirectoryName("选择Mesh导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        name = get_filename_without_extension(ctx.GetCaptureFilename())
        out_dir = os.path.join(open_dir, f"{name}_meshes")
        count = export_all_meshes_vsin(controller, out_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 个Mesh（原始数据+UV）\n保存位置: {out_dir}", "导出Mesh")
    
    ctx.Replay().AsyncInvoke("", do_export)

def export_textures_callback(ctx, data):
    """导出所有纹理"""
    open_dir = ctx.Extensions().OpenDirectoryName("选择纹理导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        name = get_filename_without_extension(ctx.GetCaptureFilename())
        out_dir = os.path.join(open_dir, f"{name}_textures")
        count = export_all_textures(controller, out_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 张纹理\n保存位置: {out_dir}", "导出纹理")
    
    ctx.Replay().AsyncInvoke("", do_export)

def export_all_callback(ctx, data):
    """一键导出所有资源"""
    open_dir = ctx.Extensions().OpenDirectoryName("选择导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        name = get_filename_without_extension(ctx.GetCaptureFilename())
        base_dir = os.path.join(open_dir, name)
        
        tex_count = export_all_textures(controller, os.path.join(base_dir, "textures"))
        mesh_count = export_all_meshes_vsin(controller, os.path.join(base_dir, "meshes"))
        buf_count = export_all_buffers(controller, os.path.join(base_dir, "buffers"))
        export_resource_list(controller, base_dir)
        
        ctx.Extensions().MessageDialog(
            f"一键导出完成！\n\n"
            f"纹理: {tex_count} 张\n"
            f"Mesh: {mesh_count} 个（原始数据+UV）\n"
            f"Buffer: {buf_count} 个\n\n"
            f"保存位置: {base_dir}",
            "导出完成"
        )
    
    ctx.Replay().AsyncInvoke("", do_export)

###############################################################################
# 插件注册
###############################################################################

def register(version: str, ctx: qrd.CaptureContext):
    print("Registering NSLG Mesh Exporter (VSIn)")
    
    # 注册菜单
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.MeshPreview, 
        ["NSLG Export", "*** 一键导出所有资源 ***"], export_all_callback)
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.MeshPreview, 
        ["NSLG Export", "导出所有Mesh（原始数据+UV）"], export_meshes_callback)
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.TextureViewer, 
        ["NSLG Export", "导出所有纹理"], export_textures_callback)
    ctx.Extensions().RegisterPanelMenu(qrd.PanelMenu.TextureViewer, 
        ["NSLG Export", "*** 一键导出所有资源 ***"], export_all_callback)

def unregister():
    print("Unregistering NSLG Mesh Exporter")
