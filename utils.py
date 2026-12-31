import re
import os
from pathlib import Path
from typing import Iterator, List, Optional, Tuple, Union
from PIL import Image, ImageOps
from datetime import datetime
from i18n import get_translator

# 文件名非法字符（Windows：\ / : * ? " < > | 及控制字符）
ILLEGAL_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')

# 基础文件名长度上限（字符数 / UTF-8 字节数），为时间戳、切片类型与扩展名留出余量
MAX_FILENAME_CHARS = 80
MAX_FILENAME_BYTES = 150

# Windows 保留设备名，单独作为文件名时保存会失败（#3）
WINDOWS_RESERVED_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    'COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8', 'COM9',
    'LPT1', 'LPT2', 'LPT3', 'LPT4', 'LPT5', 'LPT6', 'LPT7', 'LPT8', 'LPT9',
}


def truncate_filename(name: str, max_chars: int = MAX_FILENAME_CHARS,
                      max_bytes: int = MAX_FILENAME_BYTES) -> str:
    """按字符数与 UTF-8 字节数截断名称，避免超出文件系统上限（Errno 36）。

    ext4/APFS 等常见文件系统的单个文件名字节上限为 255，中文等非 ASCII 字符
    在 UTF-8 下占 3 字节，只按字符数截断仍可能超限，因此这里同时限制字节数。
    截断点始终落在完整字符边界上，不会切出半个字符。
    """
    if len(name) > max_chars:
        name = name[:max_chars]
    raw = name.encode('utf-8')
    if len(raw) <= max_bytes:
        return name
    raw = raw[:max_bytes]
    while raw:
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            raw = raw[:-1]
    return ""


def sanitize_filename(name: str) -> str:
    """过滤文件名中的非法字符，返回安全的基础名称（空时回退为 timeslice）"""
    name = ILLEGAL_FILENAME_CHARS.sub('_', (name or '').strip())
    name = name.strip('. ')
    # 过滤 Windows 保留设备名（如 CON/PRN/AUX/NUL/COM1/LPT1 等），避免保存失败（#3）。
    # 判定看第一个点之前的部分（"CON.txt" 在 Windows 上同样被当作设备名），
    # 并去掉首尾空白（"aux .png" 的基名也是 aux）。命中时在整体前面加下划线：
    # 只加后缀（CON.txt_）基名仍然是 CON，在 Windows 上依旧非法。
    stem = name.split('.', 1)[0].strip() if name else ''
    if stem.upper() in WINDOWS_RESERVED_NAMES:
        name = f"_{name}"
    # 限制长度：基础名后面还要拼时间戳 / 切片类型 / 扩展名
    name = truncate_filename(name).strip('. ')
    return name or "timeslice"


def ensure_input_dir(input_dir: Union[str, Path], lang: str = 'en') -> None:
    """校验输入目录存在且确实是目录，否则抛出带翻译的明确异常。

    “路径存在但其实是文件”时，扫描目录会得到空列表，最终报成
    “输入目录中没有找到图片”，与实际情况不符（文件明明在），因此单独拦截。
    """
    translator = get_translator(lang)
    if not os.path.exists(input_dir):
        raise FileNotFoundError(f"{translator.tr('输入目录不存在:')} {input_dir}")
    if not os.path.isdir(input_dir):
        message = translator.tr("输入路径不是目录:")
        raise NotADirectoryError(f"{message} {input_dir}")


def natural_sort_key(s: str, _nsre=re.compile('([0-9]+)')) -> List[Union[int, str]]:
    """Windows文件自然排序"""
    return [int(text) if text.isdigit() else text.lower()
            for text in _nsre.split(str(s))]


def get_file_creation_time(path: Union[str, Path]) -> float:
    """获取文件创建时间（文件扫描后被删除等 OSError 返回 0.0，不中断排序）"""
    try:
        return os.path.getctime(path)
    except OSError:
        try:
            return os.path.getmtime(path)
        except OSError:
            return 0.0


def get_file_modification_time(path: Union[str, Path]) -> float:
    """获取文件修改时间（文件消失时返回 0.0，不中断排序）"""
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


# 支持的图片后缀（按下标小写匹配，大小写不敏感）
IMAGE_SUFFIXES = {
    '.jpg', '.jpeg', '.png', '.tif', '.tiff',
    '.nef', '.dng', '.cr2', '.cr3', '.arw', '.raf', '.orf', '.rw2'
}

# RAW 格式后缀（需 rawpy 支持）
RAW_SUFFIXES = {'.nef', '.dng', '.cr2', '.cr3', '.arw', '.raf', '.orf', '.rw2'}

# 成品标记：写入 EXIF Software 字段，用于识别“本工具生成的成品”。
# 输出目录与输入目录相同时，靠它把上次生成的成品排除掉，避免成品被当成
# 素材再切一次（第二次出图里会混入上一版成品的条带）。
GENERATOR_SOFTWARE = "PhotoTimeSlice"
SOFTWARE_TAG = 0x0131


def build_output_exif() -> bytes:
    """构造写进成品的 EXIF（仅 Software 标记）"""
    exif = Image.Exif()
    exif[SOFTWARE_TAG] = GENERATOR_SOFTWARE
    return exif.tobytes()


def is_generated_output(path: Union[str, Path]) -> bool:
    """判断文件是否为本工具生成的成品（读取 EXIF Software 标记）"""
    try:
        with Image.open(path) as img:
            return img.getexif().get(SOFTWARE_TAG) == GENERATOR_SOFTWARE
    except Exception:
        # 读不到 EXIF（损坏、RAW、非图片）一律当作普通素材
        return False

# 尺寸适配策略
FIT_SCALE_CENTER = 'scale_center'   # 保持比例缩放 + 居中补边（默认）
FIT_CROP_CENTER = 'crop_center'     # 保持比例缩放 + 居中裁切
FIT_STRETCH = 'stretch'             # 拉伸铺满
FIT_NONE = 'none'                   # 不自动适配（尺寸必须一致，否则报错）
FIT_STRATEGIES = (FIT_SCALE_CENTER, FIT_CROP_CENTER, FIT_STRETCH, FIT_NONE)

# 排序方式 / 时间戳来源的合法取值（cli.run_timeslice 入口校验用，拼错时报错而不是静默走默认）
SORT_OPTIONS = ('name', 'created_time', 'modified_time')
TIMESTAMP_SOURCES = ('composition', 'first_capture', 'last_capture',
                     'first_modified', 'last_modified')


def open_image_single(path: Union[str, Path], lang: str = 'en',
                      max_side: Optional[int] = None) -> Image.Image:
    """打开单张图片（支持 RAW），返回 PIL.Image；失败抛出明确异常

    max_side：仅用于预览等只需小图的场景。JPEG 等支持 draft() 的格式会以
    不低于 2×max_side 的尺寸解码（1/2、1/4… 档位），大幅减少解码像素数与
    内存；最终尺寸由调用方再 thumbnail 到 max_side。像素安全上限仍按原图
    尺寸检查，不受 draft 影响。
    """
    translator = get_translator(lang)
    path = Path(path)
    if path.suffix.lower() in RAW_SUFFIXES:
        try:
            import rawpy
            with rawpy.imread(str(path)) as raw:
                rgb = raw.postprocess()
            return Image.fromarray(rgb)
        except ImportError:
            raise ImportError(translator.tr("请安装rawpy库以处理RAW格式: pip install rawpy"))
    try:
        img = Image.open(path)
        # 解码前先按像素上限做安全检查：Pillow 只在超过 2 倍上限时抛
        # DecompressionBombError，1~2 倍之间仅有 Warning（默认被忽略），
        # 图像仍会被完整解码进内存。这里在 load() 之前自行拦截，避免内存被吃满。
        limit = Image.MAX_IMAGE_PIXELS
        if limit is not None:
            width, height = img.size
            if width * height > limit:
                img.close()
                raise RuntimeError(
                    f"{translator.tr('图片像素总数超出安全上限，已拒绝加载')}: {path} "
                    f"(max {limit} px)")
        if max_side:
            # 预览加速：JPEG 可在解码阶段直接降采样（取 2× 留出缩略图余量），
            # 对不支持 draft 的格式是 no-op，异常也不影响正常加载
            try:
                img.draft("RGB", (max_side * 2, max_side * 2))
            except Exception:
                pass
        img.load()  # 强制读取像素数据，尽早暴露损坏文件
        # 按 EXIF Orientation 摆正方向：手机竖拍照片常以横向像素 + 方向标记存储，
        # 不处理会导致切片里出现“躺着”的照片（仅在标记非 1 时才复制，避免无谓内存开销）
        try:
            orientation = img.getexif().get(0x0112, 1)
        except Exception:
            orientation = 1
        if orientation not in (None, 1):
            img = ImageOps.exif_transpose(img)
        return img
    except RuntimeError:
        # 上面已给出明确提示（像素超限等），不要再被下面的通用分支二次包装
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        # 超大图 / 解压炸弹：给出明确提示，避免抛出难以理解的 Pillow 内部异常
        raise RuntimeError(
            f"{translator.tr('图片像素总数超出安全上限，已拒绝加载')}: {path} "
            f"(max {Image.MAX_IMAGE_PIXELS} px)")
    except Image.UnidentifiedImageError:
        raise RuntimeError(f"{translator.tr('无法识别的图片格式或文件已损坏')}: {path}")
    except Exception as e:
        raise RuntimeError(f"{translator.tr('无法打开图片')} {path}: {e}")


def fit_image(img: Image.Image, target_size: Tuple[int, int], strategy: str = FIT_SCALE_CENTER,
              fill_color: Tuple[int, int, int] = (0, 0, 0), lang: str = 'en') -> Image.Image:
    """
    将图片适配到目标尺寸。

    策略：
      scale_center：保持宽高比缩放并居中，剩余区域填充 fill_color（不失真、不损失内容）
      crop_center ：保持宽高比缩放后居中裁切，覆盖目标尺寸（不失真、损失边缘内容）
      stretch     ：直接拉伸到目标尺寸（可能变形）
      none        ：尺寸不同时抛出 ValueError（严格一致模式）
    """
    if img.size == target_size:
        return img

    translator = get_translator(lang)
    tw, th = target_size
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        raise ValueError(f"{translator.tr('非法图片尺寸:')} {img.size}")

    if strategy == FIT_STRETCH:
        return img.resize((tw, th), Image.LANCZOS)

    if strategy == FIT_CROP_CENTER:
        scale = max(tw / iw, th / ih)
        # 放大后两个方向都不得小于目标尺寸（保证居中的裁切框完全落在图内，
        # 不会因浮点取整差 1 像素而把越界部分补成黑边）
        nw = max(tw, int(round(iw * scale)))
        nh = max(th, int(round(ih * scale)))
        scaled = img.resize((nw, nh), Image.LANCZOS)
        left = max(0, (nw - tw) // 2)
        top = max(0, (nh - th) // 2)
        return scaled.crop((left, top, left + tw, top + th))

    if strategy == FIT_SCALE_CENTER:
        scale = min(tw / iw, th / ih)
        # 极端长宽比（如 5000×1 缩进 100×100）时短边缩放后取整为 0，
        # resize 会直接报 "height and width must be > 0"；短边保底 1 像素，
        # 长边不得超过目标尺寸
        nw = max(1, min(tw, int(round(iw * scale))))
        nh = max(1, min(th, int(round(ih * scale))))
        scaled = img.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new('RGB', target_size, fill_color)
        canvas.paste(scaled, ((tw - nw) // 2, (th - nh) // 2))
        return canvas

    if strategy == FIT_NONE:
        raise ValueError(
            f"{translator.tr('图片尺寸与基准不一致，且未启用自动适配:')} "
            f"{img.size} vs {target_size}")

    raise ValueError(f"{translator.tr('未知适配策略:')} {strategy}")


def iter_images(input_dir: Union[str, Path], sort_by: str = 'name', reverse: bool = False,
                fit_strategy: str = FIT_SCALE_CENTER,
                fill_color: Tuple[int, int, int] = (0, 0, 0), lang: str = 'en',
                skip_generated: bool = False) -> Iterator[Image.Image]:
    """
    流式加载并适配图片（生成器）。

    以第一张图片为基准尺寸，后续图片按 fit_strategy 自动适配。
    逐张打开 / 处理 / 释放，避免一次性将所有图片载入内存。
    skip_generated=True 时排除本工具生成的成品（输出目录与输入目录相同时使用）。
    """
    translator = get_translator(lang)
    ensure_input_dir(input_dir, lang)

    paths = get_sorted_image_paths(input_dir, sort_by, reverse, skip_generated=skip_generated)
    if not paths:
        raise FileNotFoundError(f"{translator.tr('在目录中未找到支持的图片文件')} {input_dir}")

    base_size = None
    for path in paths:
        img = open_image_single(path, lang)
        if base_size is None:
            base_size = img.size
        else:
            try:
                img = fit_image(img, base_size, fit_strategy, fill_color, lang)
            except Exception as e:
                img.close()
                raise RuntimeError(f"{translator.tr('适配图片失败:')} {path}: {e}")
        yield img


def load_images(input_dir: Union[str, Path], sort_by: str = 'name', reverse: bool = False,
                lang: str = 'en') -> List[Image.Image]:
    """加载目录中的全部图片到列表（一次性载入，兼容性接口；大目录请使用 iter_images）"""
    translator = get_translator(lang)
    ensure_input_dir(input_dir, lang)

    paths = get_sorted_image_paths(input_dir, sort_by, reverse)
    if not paths:
        raise FileNotFoundError(f"{translator.tr('在目录中未找到支持的图片文件')} {input_dir}")

    images = []
    for path in paths:
        images.append(open_image_single(path, lang))
    return images


def get_sorted_image_paths(input_dir: Union[str, Path], sort_by: str = 'name',
                           reverse: bool = False, skip_generated: bool = False) -> List[Path]:
    """返回排序后的图片路径列表（不加载图像，用于时间戳计算）

    skip_generated=True 时跳过本工具生成的成品（见 is_generated_output），
    仅在输出目录与输入目录相同时启用，避免成品被当作素材重复参与切片。
    """
    # 单次遍历目录并按下标小写匹配：避免 13 次 glob 及大小写敏感文件系统
    # 下 .JPG / .PNG 等大写后缀被漏掉的问题（相机默认常输出大写后缀）
    image_paths = []
    try:
        with os.scandir(str(input_dir)) as entries:
            for entry in entries:
                if os.path.splitext(entry.name)[1].lower() in IMAGE_SUFFIXES:
                    try:
                        if not entry.is_file():
                            continue
                    except OSError:
                        continue
                    if skip_generated and is_generated_output(entry.path):
                        continue
                    image_paths.append(Path(entry.path))
    except OSError:
        return []

    if sort_by == 'name':
        image_paths.sort(key=natural_sort_key)
    elif sort_by == 'created_time':
        image_paths.sort(key=get_file_creation_time)
    elif sort_by == 'modified_time':
        image_paths.sort(key=get_file_modification_time)
    else:
        image_paths.sort(key=natural_sort_key)

    if reverse:
        image_paths = list(reversed(image_paths))

    return image_paths


def get_exif_capture_time(path: Union[str, Path]) -> Optional[datetime]:
    """读取照片 EXIF 拍摄时间，失败返回 None"""
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            if not exif:
                return None
            # Exif 子 IFD：DateTimeOriginal / DateTimeDigitized
            exif_ifd = exif.get_ifd(0x8769)
            dt_str = exif_ifd.get(0x9003) or exif_ifd.get(0x9004)
            if not dt_str:
                # 兜底：主 IFD 的 DateTime 字段
                dt_str = exif.get(0x0132)
            if not dt_str:
                return None
            return datetime.strptime(dt_str, "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None


def format_timestamp(dt: datetime) -> str:
    """格式化时间戳为 YYYYMMDD_HHMMSS"""
    return dt.strftime("%Y%m%d_%H%M%S")


def compute_timestamp(source: str, input_dir: str, sort_by: str = 'name',
                      reverse: bool = False, skip_generated: bool = False,
                      lang: str = 'en') -> Optional[str]:
    """
    根据 source 计算文件名时间戳字符串，无可用照片时返回 None。
    source: first_capture / last_capture / first_modified / last_modified / composition
    未知 source 抛出 ValueError（不再静默当成 last_modified）。
    """
    if source not in TIMESTAMP_SOURCES:
        translator = get_translator(lang)
        raise ValueError(f"{translator.tr('不支持的时间戳来源:')} {source}")
    if source == 'composition':
        return format_timestamp(datetime.now())

    if not input_dir or not os.path.isdir(input_dir):
        return None

    paths = get_sorted_image_paths(input_dir, sort_by, reverse, skip_generated=skip_generated)
    if not paths:
        return None

    if source in ('first_capture', 'first_modified'):
        target = paths[0]
    else:
        target = paths[-1]

    if source in ('first_capture', 'last_capture'):
        dt = get_exif_capture_time(target)
        if dt is None:
            try:
                dt = datetime.fromtimestamp(os.path.getmtime(target))
            except OSError:
                return None
    else:
        try:
            dt = datetime.fromtimestamp(os.path.getmtime(target))
        except OSError:
            return None

    return format_timestamp(dt)