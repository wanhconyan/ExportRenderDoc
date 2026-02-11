# NSLG RenderDoc 纹理和Shader导出插件

## 功能列表

| 功能 | 说明 |
|------|------|
| **★ Export ALL** | **一键导出所有纹理+Shader** |
| Export All Textures | 导出所有纹理 (TGA/EXR) |
| Export Terrain Textures | 仅导出地形相关纹理 |
| Export All Shaders | 导出所有着色器 (HLSL + 字节码) |
| Export Current Draw Shaders | 导出当前DrawCall的着色器 |

## 安装方法

### 方法1: 复制到扩展目录
将 `RenderDocExporter` 文件夹复制到 RenderDoc 扩展目录：
```
C:\Users\<用户名>\AppData\Roaming\qrenderdoc\extensions\
```

### 方法2: 手动加载
1. 打开 RenderDoc
2. 菜单: `Tools` → `Extension Manager`
3. 点击 `Load Extension...`
4. 选择 `RenderDocExporter` 文件夹

## 使用方法

### 导出纹理
1. 在 RenderDoc 中打开 `NSLG.rdc` 文件
2. 进入 `Texture Viewer` 面板
3. 右键点击，选择:
   - **NSLG Export → Export All Textures**: 导出所有纹理
   - **NSLG Export → Export Terrain Textures**: 仅导出地形相关纹理

### 导出Shader
1. 在 RenderDoc 中打开 `NSLG.rdc` 文件
2. 进入 `Pipeline State` 面板
3. 右键点击，选择:
   - **NSLG Export → Export All Shaders**: 导出所有着色器
   - **NSLG Export → Export Current Draw Shaders**: 导出当前选中DrawCall的着色器

## 导出格式

### 纹理格式
- **TGA**: 普通纹理 (RGB/RGBA)
- **EXR**: 浮点纹理 (HDR)
- 纹理数组会自动导出所有切片 (slice0, slice1, ...)
- Cubemap会导出6个面 (X+, X-, Y+, Y-, Z+, Z-)

### Shader格式
- **HLSL**: 反编译的着色器代码
- **SPV/DXBC/DXIL**: 原始字节码

## 地形纹理关键词
插件会自动识别包含以下关键词的纹理:
- terrain, height, grass, rock, river, flow, baked
- diffuse, normal, splat, blend, ground, land, mountain
- cliff, sand, dirt, mud, snow, water, foam, shore

## 文件结构
```
RenderDocExporter/
├── extension.json      # 插件配置
├── __init__.py         # 插件入口
├── texture_exporter.py # 纹理导出模块
└── shader_exporter.py  # Shader导出模块
```

## 注意事项
- 需要 RenderDoc 1.0 或更高版本
- 导出大量纹理可能需要较长时间
- 确保有足够的磁盘空间
