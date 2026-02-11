###############################################################################
# Matrix Utilities for Clip-to-World Space Transformation
# 从顶点着色器常量缓冲区中提取矩阵，用于坐标空间转换
###############################################################################
import struct
import math
import renderdoc as rd

###############################################################################
# 矩阵名称匹配模式
###############################################################################

# ViewProjection / MVP 矩阵名称（用于 clip → world）
VP_MATRIX_PATTERNS = [
    'viewproj', 'viewprojection', 'vp',
    'matviewproj', 'matviewprojection',
    '_viewprojection', '_viewproj',
    'viewprojectionmatrix', 'viewprojmatrix',
    'worldviewproj', 'worldviewprojection', 'mvp', 'wvp',
    'matworldviewproj', 'matworldviewprojection',
    '_worldviewprojection', '_mvp',
    'worldviewprojectionmatrix',
    # Unity
    'unity_matrixvp', 'unity_matrix_vp',
    # UE
    'viewtoclip', 'worldtoclip',
    'svpositiontranslatedworld',
]

# World/Model 矩阵名称（用于 object → world）
WORLD_MATRIX_PATTERNS = [
    'world', 'model', 'worldmatrix', 'modelmatrix',
    'matworld', 'matmodel',
    '_world', '_model',
    'objecttoworld', 'localtoworld',
    # Unity
    'unity_objecttoworld',
    # UE
    'localtoworld',
]

###############################################################################
# 4x4 矩阵运算（列主序 flat list，共16个float）
###############################################################################

def mat4_mul_vec4(m, v):
    """4x4矩阵乘4维向量。m为16-float列主序，v为(x,y,z,w)。"""
    x, y, z, w = v
    return (
        m[0]*x + m[4]*y + m[8]*z  + m[12]*w,
        m[1]*x + m[5]*y + m[9]*z  + m[13]*w,
        m[2]*x + m[6]*y + m[10]*z + m[14]*w,
        m[3]*x + m[7]*y + m[11]*z + m[15]*w,
    )

def invert_4x4(m):
    """
    4x4矩阵求逆（列主序 flat list）。
    返回逆矩阵（16-float list），如果不可逆返回None。
    基于GLM的2x2子行列式方法。
    """
    # 列0和列1的2x2子行列式（遍历行对）
    s0 = m[0]*m[5]  - m[4]*m[1]    # rows 0,1
    s1 = m[0]*m[6]  - m[4]*m[2]    # rows 0,2
    s2 = m[0]*m[7]  - m[4]*m[3]    # rows 0,3
    s3 = m[1]*m[6]  - m[5]*m[2]    # rows 1,2
    s4 = m[1]*m[7]  - m[5]*m[3]    # rows 1,3
    s5 = m[2]*m[7]  - m[6]*m[3]    # rows 2,3

    # 列2和列3的2x2子行列式（遍历行对）
    c0 = m[8]*m[13]  - m[12]*m[9]   # rows 0,1
    c1 = m[8]*m[14]  - m[12]*m[10]  # rows 0,2
    c2 = m[8]*m[15]  - m[12]*m[11]  # rows 0,3
    c3 = m[9]*m[14]  - m[13]*m[10]  # rows 1,2
    c4 = m[9]*m[15]  - m[13]*m[11]  # rows 1,3
    c5 = m[10]*m[15] - m[14]*m[11]  # rows 2,3

    det = s0*c5 - s1*c4 + s2*c3 + s3*c2 - s4*c1 + s5*c0
    if abs(det) < 1e-12:
        return None

    d = 1.0 / det
    return [
        ( m[5]*c5  - m[6]*c4  + m[7]*c3)  * d,   # inv[0]
        (-m[1]*c5  + m[2]*c4  - m[3]*c3)  * d,   # inv[1]
        ( m[13]*s5 - m[14]*s4 + m[15]*s3) * d,   # inv[2]
        (-m[9]*s5  + m[10]*s4 - m[11]*s3) * d,   # inv[3]

        (-m[4]*c5  + m[6]*c2  - m[7]*c1)  * d,   # inv[4]
        ( m[0]*c5  - m[2]*c2  + m[3]*c1)  * d,   # inv[5]
        (-m[12]*s5 + m[14]*s2 - m[15]*s1) * d,   # inv[6]
        ( m[8]*s5  - m[10]*s2 + m[11]*s1) * d,   # inv[7]

        ( m[4]*c4  - m[5]*c2  + m[7]*c0)  * d,   # inv[8]
        (-m[0]*c4  + m[1]*c2  - m[3]*c0)  * d,   # inv[9]
        ( m[12]*s4 - m[13]*s2 + m[15]*s0) * d,   # inv[10]
        (-m[8]*s4  + m[9]*s2  - m[11]*s0) * d,   # inv[11]

        (-m[4]*c3  + m[5]*c1  - m[6]*c0)  * d,   # inv[12]
        ( m[0]*c3  - m[1]*c1  + m[2]*c0)  * d,   # inv[13]
        (-m[12]*s3 + m[13]*s1 - m[14]*s0) * d,   # inv[14]
        ( m[8]*s3  - m[9]*s1  + m[10]*s0) * d,   # inv[15]
    ]

def transpose_4x4(m):
    """转置4x4矩阵（列主序 flat list）。"""
    return [
        m[0], m[4], m[8],  m[12],
        m[1], m[5], m[9],  m[13],
        m[2], m[6], m[10], m[14],
        m[3], m[7], m[11], m[15],
    ]

###############################################################################
# 从常量缓冲区提取矩阵
###############################################################################

def _match_patterns(name, patterns):
    """检查变量名是否匹配已知矩阵名称模式。"""
    name_lower = name.lower().strip('_')
    for p in patterns:
        if p in name_lower:
            return True
    return False

def _is_4x4_matrix(var):
    """判断shader变量是否为4x4浮点矩阵。"""
    vtype = var.type
    if hasattr(vtype, 'rows') and hasattr(vtype, 'columns'):
        return vtype.rows == 4 and vtype.columns == 4
    # 有些API中矩阵可能表示为matrixDimension
    if hasattr(vtype, 'matrixByteStride'):
        return vtype.matrixByteStride >= 16
    return False

def _get_row_major(vtype):
    """
    检测常量缓冲区中矩阵是否为行主序存储。
    兼容多个RenderDoc API版本。
    """
    # v1.20+: RowMajor() 辅助方法
    if hasattr(vtype, 'RowMajor'):
        try:
            return bool(vtype.RowMajor())
        except Exception:
            pass
    # v1.20+: flags & ShaderVariableFlags.RowMajorMatrix
    if hasattr(vtype, 'flags'):
        try:
            return bool(vtype.flags & rd.ShaderVariableFlags.RowMajorMatrix)
        except Exception:
            pass
    # pre-1.20: rowMajorStorage 直接属性
    if hasattr(vtype, 'rowMajorStorage'):
        return bool(vtype.rowMajorStorage)
    # 更早版本: descriptor.rowMajorStorage
    if hasattr(vtype, 'descriptor') and hasattr(vtype.descriptor, 'rowMajorStorage'):
        return bool(vtype.descriptor.rowMajorStorage)
    return False

def _read_matrix_from_cb(cb_data, byte_offset, row_major=False):
    """
    从常量缓冲区字节数据中读取4x4浮点矩阵。
    返回列主序16-float list。
    """
    if byte_offset + 64 > len(cb_data):
        return None
    floats = struct.unpack_from('16f', cb_data, byte_offset)
    m = list(floats)
    if row_major:
        # 行主序→列主序
        m = transpose_4x4(m)
    return m

def _validate_matrix_ordering(m_raw, sample_clips):
    """
    尝试两种矩阵排序（原始和转置），返回使 w 分量最接近 1.0 的那个。
    m_raw: 从 CB 读取的 16-float list（已根据 flag 处理过）
    sample_clips: 几个裁剪空间位置 (x,y,z,w) 的列表
    返回最佳列主序矩阵。
    """
    if not sample_clips:
        return m_raw

    m_transposed = transpose_4x4(m_raw)
    candidates = [m_raw, m_transposed]
    best_matrix = m_raw
    best_score = float('inf')

    for candidate in candidates:
        inv = invert_4x4(candidate)
        if inv is None:
            continue
        total_err = 0.0
        valid = 0
        for clip in sample_clips:
            rx, ry, rz, rw = mat4_mul_vec4(inv, clip)
            # 世界空间点的 w 应该接近 1.0
            total_err += abs(rw - 1.0)
            valid += 1
        if valid > 0:
            avg_err = total_err / valid
            if avg_err < best_score:
                best_score = avg_err
                best_matrix = candidate

    if best_matrix is not m_raw:
        print(f"[matrix_utils] Auto-validation: transposed ordering selected (w_err={best_score:.4f})")
    else:
        print(f"[matrix_utils] Auto-validation: original ordering confirmed (w_err={best_score:.4f})")

    return best_matrix

def extract_vp_matrix(controller, state, sample_clips=None):
    """
    从顶点着色器常量缓冲区提取 ViewProjection 或 MVP 矩阵。
    sample_clips: 可选的裁剪空间位置列表，用于自动验证矩阵排序。
    返回 (matrix_col_major, name) 或 (None, None)。
    """
    return _extract_matrix(controller, state, VP_MATRIX_PATTERNS, "VP/MVP", sample_clips)

def extract_world_matrix(controller, state):
    """
    从顶点着色器常量缓冲区提取 World/Model 矩阵。
    返回 (matrix_col_major, name) 或 (None, None)。
    """
    return _extract_matrix(controller, state, WORLD_MATRIX_PATTERNS, "World")

def _extract_matrix(controller, state, patterns, label, sample_clips=None):
    """通用矩阵提取逻辑。"""
    try:
        refl = state.GetShaderReflection(rd.ShaderStage.Vertex)
        if refl is None:
            return None, None

        cblocks = refl.constantBlocks
        if not cblocks:
            return None, None

        # 第一遍：精确匹配已知名称
        for slot, cb in enumerate(cblocks):
            try:
                bind = state.GetConstantBuffer(rd.ShaderStage.Vertex, slot, 0)
                if bind.resourceId == rd.ResourceId.Null():
                    continue
                cb_data = bytes(controller.GetBufferData(bind.resourceId, bind.byteOffset, bind.byteSize))
                if len(cb_data) < 64:
                    continue
            except:
                continue

            for var in cb.variables:
                if not _is_4x4_matrix(var):
                    continue
                if _match_patterns(var.name, patterns):
                    row_major = _get_row_major(var.type)
                    m = _read_matrix_from_cb(cb_data, var.byteOffset, row_major)
                    if m is not None:
                        print(f"[matrix_utils] Found {label} matrix: '{var.name}' in CB '{cb.name}' slot {slot} (row_major={row_major})")
                        if sample_clips:
                            m = _validate_matrix_ordering(m, sample_clips)
                        return m, var.name

        # 第二遍（fallback）：使用第一个找到的4x4矩阵
        for slot, cb in enumerate(cblocks):
            try:
                bind = state.GetConstantBuffer(rd.ShaderStage.Vertex, slot, 0)
                if bind.resourceId == rd.ResourceId.Null():
                    continue
                cb_data = bytes(controller.GetBufferData(bind.resourceId, bind.byteOffset, bind.byteSize))
                if len(cb_data) < 64:
                    continue
            except:
                continue

            for var in cb.variables:
                if _is_4x4_matrix(var):
                    row_major = _get_row_major(var.type)
                    m = _read_matrix_from_cb(cb_data, var.byteOffset, row_major)
                    if m is not None:
                        print(f"[matrix_utils] Fallback: using first 4x4 matrix '{var.name}' in CB '{cb.name}' as {label} (row_major={row_major})")
                        if sample_clips:
                            m = _validate_matrix_ordering(m, sample_clips)
                        return m, var.name

        return None, None

    except Exception as e:
        print(f"[matrix_utils] Error extracting {label} matrix: {e}")
        return None, None

def _sanitize(v, fallback=0.0):
    """清理非有限浮点数。"""
    return v if math.isfinite(v) else fallback

def clip_to_world(x, y, z, w, inv_vp):
    """
    将裁剪空间坐标转换为世界空间。
    inv_vp: inverse(VP) 列主序16-float list
    返回 (wx, wy, wz)
    """
    rx, ry, rz, rw = mat4_mul_vec4(inv_vp, (x, y, z, w))
    if abs(rw) > 1e-7:
        wx, wy, wz = rx / rw, ry / rw, rz / rw
    else:
        wx, wy, wz = rx, ry, rz
    return (_sanitize(wx), _sanitize(wy), _sanitize(wz))

def object_to_world(x, y, z, world_matrix):
    """
    将物体空间坐标转换为世界空间。
    world_matrix: World矩阵 列主序16-float list
    返回 (wx, wy, wz)
    """
    rx, ry, rz, rw = mat4_mul_vec4(world_matrix, (x, y, z, 1.0))
    if abs(rw) > 1e-7:
        wx, wy, wz = rx / rw, ry / rw, rz / rw
    else:
        wx, wy, wz = rx, ry, rz
    return (_sanitize(wx), _sanitize(wy), _sanitize(wz))
