###############################################################################
# Mesh & Buffer Exporter Module
# 导出模型和缓冲区资源
# 支持裁剪空间→世界空间转换
###############################################################################
import os
import struct
import math
import renderdoc as rd
from .matrix_utils import (
    extract_vp_matrix, extract_world_matrix,
    invert_4x4, clip_to_world, object_to_world,
)

def _sanitize_float(v, fallback=0.0):
    """清理非有限浮点数（NaN/Inf）为回退值。"""
    if math.isfinite(v):
        return v
    return fallback

# 顶点/索引读取上限
MAX_VERTICES = 65536
MAX_INDICES = 65536

def get_filename_without_extension(path):
    base_name = os.path.basename(path)
    file_name, _ = os.path.splitext(base_name)
    return file_name

def _get_front_ccw(controller):
    """
    检测光栅化器前面绕序。
    返回 True 表示 CCW 为前面（OBJ 兼容），False 表示 CW 为前面（需要翻转）。
    """
    try:
        pipe = controller.GetD3D11PipelineState()
        if pipe is not None and hasattr(pipe, 'rasterizer'):
            return bool(pipe.rasterizer.state.frontCCW)
    except Exception:
        pass
    try:
        pipe = controller.GetD3D12PipelineState()
        if pipe is not None and hasattr(pipe, 'rasterizer'):
            return bool(pipe.rasterizer.state.frontCCW)
    except Exception:
        pass
    try:
        pipe = controller.GetVulkanPipelineState()
        if pipe is not None and hasattr(pipe, 'rasterizer'):
            return bool(pipe.rasterizer.frontCCW)
    except Exception:
        pass
    # DX 默认 CW 前面
    return False

def _read_vsin_positions(controller, state, action):
    """
    回退方案：从VSIn原始顶点缓冲区读取物体空间位置。
    返回 (positions, indices, topology) 或 (None, None, None)。
    """
    attrs = state.GetVertexInputs()
    vbs = state.GetVBuffers()
    ib = state.GetIBuffer()

    if not vbs or not attrs:
        return None, None, None

    # 查找位置属性
    pos_attr = None
    for attr in attrs:
        name_lower = attr.name.lower()
        if 'position' in name_lower or name_lower == 'pos' or name_lower.startswith('in_pos'):
            pos_attr = attr
            break
    if pos_attr is None and attrs:
        pos_attr = attrs[0]
    if pos_attr is None:
        return None, None, None

    # 读取顶点缓冲区
    if pos_attr.vertexBuffer >= len(vbs):
        return None, None, None
    vb = vbs[pos_attr.vertexBuffer]
    if vb.resourceId == rd.ResourceId.Null():
        return None, None, None
    # 限制索引读取量
    idx_stride = ib.byteStride if ib.byteStride > 0 else 2
    ib_read_size = min(action.numIndices * idx_stride, MAX_INDICES * idx_stride)

    # 读取索引缓冲区
    indices = []
    if ib.resourceId != rd.ResourceId.Null():
        ib_data = bytes(controller.GetBufferData(ib.resourceId, ib.byteOffset, ib_read_size))
        num_idx = min(action.numIndices, len(ib_data) // idx_stride)
        for i in range(num_idx):
            off = i * idx_stride
            if idx_stride == 2:
                indices.append(struct.unpack_from('H', ib_data, off)[0])
            else:
                indices.append(struct.unpack_from('I', ib_data, off)[0])
    if not indices:
        return None, None, None

    # 读取顶点位置（按需读取 VB）
    max_idx = max(indices)
    num_verts = max_idx + 1
    vb_read_size = (num_verts) * vb.byteStride
    vb_data = bytes(controller.GetBufferData(vb.resourceId, vb.byteOffset, vb_read_size))

    positions = []
    for vi in range(num_verts):
        off = vi * vb.byteStride + pos_attr.byteOffset
        if off + 12 <= len(vb_data):
            x, y, z = struct.unpack_from('fff', vb_data, off)
            # 清理 NaN/Inf（2D/UI顶点的Z可能未初始化）
            x = _sanitize_float(x, 0.0)
            y = _sanitize_float(y, 0.0)
            z = _sanitize_float(z, 0.0)
            positions.append((x, y, z))
        else:
            positions.append((0, 0, 0))

    return positions, indices, state.GetPrimitiveTopology()

def save_mesh(controller, action, output_dir, mesh_name):
    """导出单个DrawCall的Mesh为OBJ格式（世界空间）"""
    try:
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)

        # 设置到该事件
        controller.SetFrameEvent(action.eventId, True)

        # 获取管线状态
        state = controller.GetPipelineState()

        # 导出为OBJ
        out_path = os.path.join(output_dir, f"{mesh_name}.obj")

        # ------------------------------------------------------------------
        # 路径A：从VSOut(裁剪空间) + inverse(VP) → 世界空间
        # ------------------------------------------------------------------
        postvs = controller.GetPostVSData(0, 0, rd.MeshDataStage.VSOut)

        if postvs.numIndices > 0:
            stride = postvs.vertexByteStride
            if stride <= 0:
                print(f"[mesh_exporter] PostVS stride=0 for event {action.eventId}, falling back to VSIn")
            else:
                # 限制读取量
                vtx_read_size = MAX_VERTICES * stride
                idx_read_stride = postvs.indexByteStride if postvs.indexByteStride > 0 else 4
                idx_read_size = MAX_INDICES * idx_read_stride

                indices_data = controller.GetBufferData(postvs.indexResourceId, postvs.indexByteOffset, idx_read_size) if postvs.indexResourceId != rd.ResourceId.Null() else bytes()
                vertex_data = controller.GetBufferData(postvs.vertexResourceId, postvs.vertexByteOffset, vtx_read_size)

            sample_clips = []
            if stride > 0 and len(vertex_data) >= stride:
                num_samples = min(8, len(vertex_data) // stride)
                for si in range(num_samples):
                    off = si * stride
                    if off + 16 <= len(vertex_data):
                        x, y, z, w = struct.unpack_from('ffff', bytes(vertex_data), off)
                        if abs(w) > 1e-7:  # 跳过无效的w=0顶点
                            sample_clips.append((x, y, z, w))

                vp_matrix, mat_name = extract_vp_matrix(controller, state, sample_clips)
                inv_vp = invert_4x4(vp_matrix) if vp_matrix else None

                if inv_vp is not None:
                    # 检测面绕序
                    front_ccw = _get_front_ccw(controller)
                    flip_winding = not front_ccw  # CW前面需要翻转为CCW给OBJ

                    num_verts = min(len(vertex_data) // stride, MAX_VERTICES)

                    with open(out_path, 'w') as f:
                        f.write(f"# Exported from RenderDoc\n")
                        f.write(f"# Event ID: {action.eventId}\n")
                        f.write(f"# Space: World (clip -> world via inverse '{mat_name}')\n")
                        f.write(f"# Vertices: {num_verts}\n")
                        f.write(f"# frontCCW: {front_ccw}, winding_flipped: {flip_winding}\n")
                        # 诊断：矩阵值
                        f.write(f"# Matrix ({mat_name}): {' '.join(f'{v:.6f}' for v in vp_matrix)}\n")
                        # 诊断：采样顶点对比
                        for si, sc in enumerate(sample_clips[:3]):
                            wx, wy, wz = clip_to_world(sc[0], sc[1], sc[2], sc[3], inv_vp)
                            f.write(f"# Sample[{si}] clip=({sc[0]:.4f},{sc[1]:.4f},{sc[2]:.4f},{sc[3]:.4f}) -> world=({wx:.4f},{wy:.4f},{wz:.4f})\n")
                        f.write("\n")

                        # 读取float4位置并转换到世界空间
                        for i in range(num_verts):
                            offset = i * stride
                            if offset + 16 <= len(vertex_data):
                                x, y, z, w = struct.unpack_from('ffff', bytes(vertex_data), offset)
                                wx, wy, wz = clip_to_world(x, y, z, w, inv_vp)
                                f.write(f"v {wx} {wy} {wz}\n")
                            elif offset + 12 <= len(vertex_data):
                                x, y, z = struct.unpack_from('fff', bytes(vertex_data), offset)
                                wx, wy, wz = clip_to_world(x, y, z, 1.0, inv_vp)
                                f.write(f"v {wx} {wy} {wz}\n")

                        f.write("\n")

                        # 写入面（OBJ需要CCW，DX默认CW→翻转i1/i2）
                        if postvs.topology == rd.Topology.TriangleList:
                            idx_s = postvs.indexByteStride
                            num_indices = min(len(indices_data) // idx_s, MAX_INDICES) if idx_s > 0 else 0
                            for i in range(0, num_indices - 2, 3):
                                fmt = 'HHH' if idx_s == 2 else 'III'
                                offset = i * idx_s
                                if offset + idx_s * 3 <= len(indices_data):
                                    i0, i1, i2 = struct.unpack_from(fmt, bytes(indices_data), offset)
                                    if flip_winding:
                                        f.write(f"f {i0+1} {i2+1} {i1+1}\n")
                                    else:
                                        f.write(f"f {i0+1} {i1+1} {i2+1}\n")

                    return True, out_path

        # ------------------------------------------------------------------
        # 路径B（回退）：从VSIn(物体空间) + World矩阵 → 世界空间
        # ------------------------------------------------------------------
        print(f"[mesh_exporter] VP matrix not found for event {action.eventId}, falling back to VSIn")
        positions, indices, topology = _read_vsin_positions(controller, state, action)
        if positions is None:
            return False, None

        # 尝试提取World矩阵
        world_matrix, wmat_name = extract_world_matrix(controller, state)
        space_label = f"World (object -> world via '{wmat_name}')" if world_matrix else "Object (no transform matrix found)"
        if world_matrix is None:
            print(f"[mesh_exporter] World matrix not found for event {action.eventId}, exporting object space")

        # 检测面绕序
        front_ccw = _get_front_ccw(controller)
        flip_winding = not front_ccw

        # 变换位置
        world_positions = []
        for p in positions:
            if world_matrix:
                wx, wy, wz = object_to_world(p[0], p[1], p[2], world_matrix)
            else:
                wx, wy, wz = p
            world_positions.append((wx, wy, wz))

        # 生成 UV（XZ 平面投影）
        xs = [p[0] for p in world_positions]
        zs = [p[2] for p in world_positions]
        min_x, max_x = min(xs), max(xs)
        min_z, max_z = min(zs), max(zs)
        rx = max_x - min_x if max_x > min_x else 1.0
        rz = max_z - min_z if max_z > min_z else 1.0
        uvs = [((p[0] - min_x) / rx, (p[2] - min_z) / rz) for p in world_positions]

        # 计算顶点法线（叉积累加 + 归一化）
        normals = [[0.0, 0.0, 0.0] for _ in world_positions]
        for i in range(0, len(indices), 3):
            if i + 2 < len(indices):
                i0, i1, i2 = indices[i], indices[i+1], indices[i+2]
                if flip_winding:
                    i1, i2 = i2, i1
                if i0 < len(world_positions) and i1 < len(world_positions) and i2 < len(world_positions):
                    v0, v1, v2 = world_positions[i0], world_positions[i1], world_positions[i2]
                    e1 = (v1[0]-v0[0], v1[1]-v0[1], v1[2]-v0[2])
                    e2 = (v2[0]-v0[0], v2[1]-v0[1], v2[2]-v0[2])
                    nx = e1[1]*e2[2] - e1[2]*e2[1]
                    ny = e1[2]*e2[0] - e1[0]*e2[2]
                    nz = e1[0]*e2[1] - e1[1]*e2[0]
                    for idx in [i0, i1, i2]:
                        normals[idx][0] += nx
                        normals[idx][1] += ny
                        normals[idx][2] += nz
        for i in range(len(normals)):
            n = normals[i]
            l = math.sqrt(n[0]**2 + n[1]**2 + n[2]**2)
            if l > 1e-7:
                normals[i] = (n[0]/l, n[1]/l, n[2]/l)
            else:
                normals[i] = (0, 1, 0)

        with open(out_path, 'w') as f:
            f.write(f"# Exported from RenderDoc (VSIn fallback)\n")
            f.write(f"# Event ID: {action.eventId}\n")
            f.write(f"# Space: {space_label}\n")
            f.write(f"# Vertices: {len(world_positions)}, Indices: {len(indices)}\n")
            f.write(f"# frontCCW: {front_ccw}, winding_flipped: {flip_winding}\n\n")

            for p in world_positions:
                f.write(f"v {p[0]} {p[1]} {p[2]}\n")
            f.write("\n")

            for uv in uvs:
                f.write(f"vt {uv[0]} {uv[1]}\n")
            f.write("\n")

            for n in normals:
                f.write(f"vn {n[0]} {n[1]} {n[2]}\n")
            f.write("\n")

            if topology == rd.Topology.TriangleList:
                for i in range(0, len(indices), 3):
                    if i + 2 < len(indices):
                        i0, i1, i2 = indices[i]+1, indices[i+1]+1, indices[i+2]+1
                        if flip_winding:
                            f.write(f"f {i0}/{i0}/{i0} {i2}/{i2}/{i2} {i1}/{i1}/{i1}\n")
                        else:
                            f.write(f"f {i0}/{i0}/{i0} {i1}/{i1}/{i1} {i2}/{i2}/{i2}\n")

        return True, out_path

    except Exception as e:
        print(f"Error exporting mesh: {e}")
        import traceback
        traceback.print_exc()
        return False, None

def _count_draws(action_list):
    """递归统计 DrawCall 总数。"""
    count = 0
    for action in action_list:
        if action.flags & rd.ActionFlags.Drawcall and action.numIndices > 0:
            count += 1
        if hasattr(action, 'children') and action.children:
            count += _count_draws(action.children)
    return count

def export_all_meshes(ctx, controller, output_dir):
    """导出所有DrawCall的Mesh"""
    exported_count = 0
    actions = controller.GetRootActions()
    total_draws = _count_draws(actions)
    current = [0]  # mutable counter for nested scope
    print(f"[mesh_exporter] Total draw calls to process: {total_draws}")

    def process_actions(action_list):
        nonlocal exported_count
        for action in action_list:
            if action.flags & rd.ActionFlags.Drawcall:
                if action.numIndices > 0:
                    current[0] += 1
                    mesh_name = f"mesh_event{action.eventId}"
                    print(f"[{current[0]}/{total_draws}] Exporting event {action.eventId} ({action.numIndices} indices)...")
                    success, _ = save_mesh(controller, action, output_dir, mesh_name)
                    if success:
                        exported_count += 1

            if hasattr(action, 'children') and action.children:
                process_actions(action.children)

    process_actions(actions)
    print(f"[mesh_exporter] Done: exported {exported_count}/{total_draws} meshes")
    return exported_count

def export_all_buffers(ctx, controller, output_dir):
    """导出所有Buffer资源"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    exported_count = 0
    
    for res in resources:
        if res.type != rd.ResourceType.Buffer:
            continue
        
        try:
            buf_data = controller.GetBufferData(res.resourceId, 0, 0)
            if len(buf_data) == 0:
                continue
            
            buf_name = res.name if res.name else str(int(res.resourceId))
            buf_name = buf_name.replace('/', '_').replace('\\', '_').replace(':', '_')
            
            out_path = os.path.join(output_dir, f"{buf_name}.bin")
            with open(out_path, 'wb') as f:
                f.write(bytes(buf_data))
            
            exported_count += 1
            print(f"Exported buffer: {buf_name} ({len(buf_data)} bytes)")
            
        except Exception as e:
            print(f"Error exporting buffer {res.name}: {e}")
    
    return exported_count

def export_resource_list(ctx, controller, output_dir):
    """导出资源列表"""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    resources = controller.GetResources()
    
    out_path = os.path.join(output_dir, "resource_list.txt")
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write("=" * 80 + "\n")
        f.write("RenderDoc Resource List\n")
        f.write("=" * 80 + "\n\n")
        
        # 按类型分组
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

# ============ Callback Functions ============

def export_all_meshes_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择Mesh导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_meshes")
        count = export_all_meshes(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 个Mesh\n保存位置: {output_dir}", "导出Mesh")
    
    ctx.Replay().AsyncInvoke("", do_export)

def export_all_buffers_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择Buffer导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, f"{capture_name}_buffers")
        count = export_all_buffers(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(f"导出完成！\n共导出 {count} 个Buffer\n保存位置: {output_dir}", "导出Buffer")
    
    ctx.Replay().AsyncInvoke("", do_export)

def export_resource_list_callback(ctx, data):
    open_dir = ctx.Extensions().OpenDirectoryName("选择导出目录", os.path.expanduser("~/Documents"))
    if not open_dir:
        return
    
    def do_export(controller):
        capture_name = get_filename_without_extension(ctx.GetCaptureFilename())
        output_dir = os.path.join(open_dir, capture_name)
        path = export_resource_list(ctx, controller, output_dir)
        ctx.Extensions().MessageDialog(f"资源列表已导出到:\n{path}", "导出资源列表")
    
    ctx.Replay().AsyncInvoke("", do_export)
