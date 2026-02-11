###############################################################################
# fix_linear_to_srgb.py
# 将从 RenderDoc 导出的线性空间 Diffuse 纹理转换为 sRGB 编码
# 用法: python fix_linear_to_srgb.py [输入目录] [输出目录]
###############################################################################
import os
import sys
import glob
import numpy as np
from PIL import Image


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    """
    精确 sRGB 传递函数 (IEC 61966-2-1 标准)
    输入/输出范围: [0.0, 1.0]
    """
    srgb = np.where(
        linear <= 0.0031308,
        linear * 12.92,
        1.055 * np.power(np.clip(linear, 0.0031308, 1.0), 1.0 / 2.4) - 0.055
    )
    return np.clip(srgb, 0.0, 1.0)


def convert_image(input_path: str, output_path: str) -> bool:
    """转换单张图片: Linear → sRGB"""
    try:
        img = Image.open(input_path)
        # 转为 float32 归一化到 [0, 1]
        arr = np.asarray(img, dtype=np.float32) / 255.0
        # 只对 RGB 通道做伽马校正, Alpha 通道保持不变
        if arr.ndim == 3 and arr.shape[2] == 4:
            rgb = linear_to_srgb(arr[:, :, :3])
            alpha = arr[:, :, 3:4]
            result = np.concatenate([rgb, alpha], axis=2)
        elif arr.ndim == 3 and arr.shape[2] == 3:
            result = linear_to_srgb(arr)
        else:
            # 灰度图或其他格式, 直接转换
            result = linear_to_srgb(arr)
        # 转回 uint8
        result_uint8 = (result * 255.0 + 0.5).astype(np.uint8)
        out_img = Image.fromarray(result_uint8, mode=img.mode)
        out_img.save(output_path)
        return True
    except Exception as e:
        print(f"  [ERROR] {input_path}: {e}")
        return False


def process_directory(input_dir: str, output_dir: str, pattern: str = "*.png"):
    """批量处理目录中的图片"""
    if not os.path.isdir(input_dir):
        print(f"输入目录不存在: {input_dir}")
        return 0

    os.makedirs(output_dir, exist_ok=True)

    files = sorted(glob.glob(os.path.join(input_dir, pattern)))
    if not files:
        print(f"在 {input_dir} 中未找到匹配 {pattern} 的文件")
        return 0

    success_count = 0
    for filepath in files:
        filename = os.path.basename(filepath)
        out_path = os.path.join(output_dir, filename)
        print(f"  处理: {filename} ...", end="", flush=True)
        if convert_image(filepath, out_path):
            print(" OK")
            success_count += 1
        else:
            print(" FAILED")

    return success_count


def main():
    # 默认路径
    base_dir = os.path.dirname(os.path.abspath(__file__))
    textures_dir = os.path.join(base_dir, "ResS", "NSLG", "textures")

    # 支持自定义路径
    if len(sys.argv) >= 3:
        input_dir = sys.argv[1]
        output_dir = sys.argv[2]
        print(f"=== Linear → sRGB 伽马校正 ===")
        print(f"输入: {input_dir}")
        print(f"输出: {output_dir}")
        count = process_directory(input_dir, output_dir)
        print(f"\n完成! 共处理 {count} 张图片")
        return

    print("=== Linear → sRGB Diffuse 纹理伽马校正 ===\n")
    total = 0

    # 1. 处理 Diffuse/ 目录
    diffuse_dir = os.path.join(textures_dir, "Diffuse")
    diffuse_out = os.path.join(textures_dir, "Diffuse_sRGB")
    if os.path.isdir(diffuse_dir):
        print(f"[1/3] 处理 Diffuse/ 目录 (PNG)...")
        total += process_directory(diffuse_dir, diffuse_out, "*.png")
        print()

    # 2. 处理 png/ 目录中的 Diffuse 相关文件
    png_dir = os.path.join(textures_dir, "png")
    png_out = os.path.join(textures_dir, "png_sRGB")
    if os.path.isdir(png_dir):
        print(f"[2/3] 处理 png/ 目录中的 Diffuse 文件...")
        diffuse_pngs = sorted(glob.glob(os.path.join(png_dir, "Diffuse*.png")))
        if diffuse_pngs:
            os.makedirs(png_out, exist_ok=True)
            for fp in diffuse_pngs:
                fn = os.path.basename(fp)
                out = os.path.join(png_out, fn)
                print(f"  处理: {fn} ...", end="", flush=True)
                if convert_image(fp, out):
                    print(" OK")
                    total += 1
                else:
                    print(" FAILED")
        print()

    # 3. 处理 tga/ 目录中的 Diffuse 相关文件
    tga_dir = os.path.join(textures_dir, "tga")
    tga_out = os.path.join(textures_dir, "tga_sRGB")
    if os.path.isdir(tga_dir):
        print(f"[3/3] 处理 tga/ 目录中的 Diffuse 文件...")
        diffuse_tgas = sorted(glob.glob(os.path.join(tga_dir, "Diffuse*.tga")))
        if diffuse_tgas:
            os.makedirs(tga_out, exist_ok=True)
            for fp in diffuse_tgas:
                fn = os.path.basename(fp)
                # TGA 输出也转为 PNG 以方便查看
                out_fn = os.path.splitext(fn)[0] + ".png"
                out = os.path.join(tga_out, out_fn)
                print(f"  处理: {fn} → {out_fn} ...", end="", flush=True)
                if convert_image(fp, out):
                    print(" OK")
                    total += 1
                else:
                    print(" FAILED")
        print()

    print(f"=== 全部完成! 共处理 {total} 张 Diffuse 纹理 ===")
    print(f"校正后文件位置:")
    if os.path.isdir(diffuse_out):
        print(f"  Diffuse_sRGB/  : {diffuse_out}")
    if os.path.isdir(png_out):
        print(f"  png_sRGB/      : {png_out}")
    if os.path.isdir(tga_out):
        print(f"  tga_sRGB/      : {tga_out}")


if __name__ == "__main__":
    main()
