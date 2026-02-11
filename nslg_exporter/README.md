# NSLG Exporter - RenderDoc Extension

## 安装方法

### 方法1: 复制到RenderDoc扩展目录

1. 找到RenderDoc扩展目录:
   - Windows: `%APPDATA%\qrenderdoc\extensions\`
   - Linux: `~/.local/share/qrenderdoc/extensions/`
   - macOS: `~/Library/Application Support/qrenderdoc/extensions/`

2. 将整个 `nslg_exporter` 文件夹复制到扩展目录

3. 重启RenderDoc

### 方法2: 在RenderDoc中添加扩展路径

1. 打开RenderDoc
2. 菜单: `Tools` → `Manage Extensions`
3. 点击 `Add` 添加路径: `D:\AiTool\NSLG_TerrainTech\RenderDocExporter\nslg_exporter`
4. 重启RenderDoc

## 使用方法

1. 在RenderDoc中打开capture文件 (.rdc)
2. 打开 `Mesh Viewer` 或 `Texture Viewer` 面板
3. 右键点击面板空白处
4. 选择 `NSLG Exporter` 菜单:
   - `Export All Resources` - 导出所有资源(纹理+Mesh+Buffer)
   - `Export All Meshes (VSIn+UV)` - 只导出Mesh(原始数据+UV)

## 功能特点

- **原始顶点数据**: 使用VSIn而不是VSOut,获取未经变换的原始顶点位置
- **UV坐标**: 自动读取原始UV,如果没有则根据XZ坐标生成
- **法线**: 自动读取或计算顶点法线
- **OBJ格式**: 导出标准OBJ格式,包含v/vt/vn/f

## 故障排除

如果菜单没有出现:
1. 检查RenderDoc控制台(Window → Python Shell)是否有错误
2. 确保Python路径正确
3. 尝试重启RenderDoc
4. 检查扩展是否在 `Tools → Manage Extensions` 中显示
