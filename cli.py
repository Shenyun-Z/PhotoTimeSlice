import os
from pathlib import Path
from typing import Callable, Optional
from datetime import datetime

from utils import (
    iter_images, get_sorted_image_paths, sanitize_filename, FIT_SCALE_CENTER,
    build_output_exif, compute_timestamp, ensure_input_dir,
)
from slices import (
    create_vertical_slice,
    create_horizontal_slice,
    create_circular_sector_slice,
    create_elliptical_sector_slice,
    create_elliptical_band_slice,
    create_rectangular_band_slice,
    create_circular_band_slice,
    create_vertical_s_slice,
    create_horizontal_s_slice
)
from i18n import Translator, get_translator as _cached_translator


# 允许的输出格式白名单（扩展名不可来自调用方的任意字符串）
ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png', 'webp'}

# 切片类型 -> 文件名中使用的简称（i18n key，随 lang 翻译）
SLICE_TYPE_NAME_KEYS = {
    "vertical": "垂直",
    "horizontal": "水平",
    "circular_sector": "圆形扇形",
    "elliptical_sector": "椭圆形扇形",
    "elliptical_band": "椭圆形环带",
    "rectangular_band": "矩形环带",
    "circular_band": "圆形环带",
    "vertical_s": "垂直S型",
    "horizontal_s": "水平S型"
}
KNOWN_SLICE_TYPES = frozenset(SLICE_TYPE_NAME_KEYS)


def normalize_extension(extension: str, lang: str = 'en') -> str:
    """校验并规范化输出扩展名。

    扩展名会被拼进输出文件名，必须限制在白名单内，否则形如
    ``extension="png/../../x"`` 的取值会把文件写到输出目录之外（路径穿越）。
    """
    ext = str(extension or '').strip().lstrip('.').lower()
    if ext not in ALLOWED_EXTENSIONS:
        translator = get_translator(lang)
        raise ValueError(f"{translator.tr('不支持的文件格式:')} {extension}")
    return ext


def validate_slice_type(slice_type: str, lang: str = 'en') -> str:
    """校验切片类型必须是已知类型。

    `slice_type` 既决定调度哪个切片函数，也会出现在输出文件名里（多语言翻译后的
    简称）。不校验的话，``slice_type="../../evil"`` 这类取值查不到简称时会原样
    拼进文件名，造成路径穿越或写入非法文件名。
    """
    if slice_type not in KNOWN_SLICE_TYPES:
        translator = get_translator(lang)
        raise ValueError(f"{translator.tr('未知切片类型:')} {slice_type}")
    return slice_type


class OperationCancelled(Exception):
    """任务被用户主动取消时抛出。由进度回调链抛出，run_timeslice 识别并透传。"""


def get_translator(lang: str) -> Translator:
    """获取翻译器（按语言缓存的实例，避免每张图片重复解析语言包）"""
    return _cached_translator(lang)


def generate_output_filename(base_name: str, include_timestamp: bool, include_slice_type: bool,
                             slice_type: str, extension: str, timestamp_str: Optional[str] = None,
                             lang: str = 'en') -> str:
    """生成输出文件名（切片类型名称随语言切换）。

    输出的文件名始终是一个安全的纯文件名（不含路径分隔符、不会逃出输出目录）：
    基础名、时间戳、切片类型简称都经过清洗，扩展名必须通过白名单校验，
    slice_type 必须是已知切片类型。
    """
    translator = get_translator(lang)
    validate_slice_type(slice_type, lang)
    extension = normalize_extension(extension, lang)
    parts = [sanitize_filename(base_name)]

    if include_timestamp:
        # timestamp_str 允许外部传入（API 调用方），同样过滤非法字符
        timestamp = timestamp_str if timestamp_str else datetime.now().strftime("%Y%m%d_%H%M%S")
        parts.append(sanitize_filename(timestamp))

    if include_slice_type:
        # 切片类型简称（经翻译器转换，支持中英文）
        parts.append(sanitize_filename(translator.tr(SLICE_TYPE_NAME_KEYS[slice_type])))

    # 用"-"连接所有部分
    filename = "-".join(filter(None, parts))

    return f"{filename}.{extension}"


def run_timeslice(input_dir: str, output_dir: str, slice_type: str, position: str = "center",
                  linear: bool = False, reverse: bool = False,
                  sort_by: str = 'name', output_basename: str = 'timeslice',
                  include_timestamp: bool = False,
                  include_slice_type: bool = False, extension: str = 'jpg',
                  progress_callback: Optional[Callable[[int], None]] = None,
                  lang: str = 'en', timestamp_source: str = 'composition',
                  fit_strategy: str = FIT_SCALE_CENTER,
                  fill_color: tuple = (0, 0, 0)) -> str:
    """
    生成时间切片（纯 API 核心调度）。

    采用流式加载：逐张读取、适配并释放图片，避免一次性将所有图片载入内存。
    尺寸适配策略由 fit_strategy 指定（见 utils.FIT_* 常量）：
      - scale_center：缩放居中补边（默认）
      - crop_center ：缩放后居中裁切
      - stretch     ：拉伸铺满
      - none        ：尺寸不一致时报错
    """
    translator = get_translator(lang)
    # 扩展名白名单校验（防路径穿越 + 稳定格式分支）
    extension = normalize_extension(extension, lang)
    # 切片类型校验：未知类型要在触碰文件系统之前就拒绝，避免先建出空输出目录
    validate_slice_type(slice_type, lang)

    # 输入目录必须存在且确实是目录
    ensure_input_dir(input_dir, lang)

    # 创建输出目录
    try:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
    except Exception as e:
        raise Exception(f"{translator.tr('无法创建输出目录:')} {str(e)}")

    # 检查输出目录是否可写
    if not os.access(output_dir, os.W_OK):
        raise Exception(f"{translator.tr('输出目录不可写:')} {output_dir}")

    # 输出目录与输入目录相同时，必须把上次生成的成品排除在外：
    # 否则成品会被当成素材再次参与切片（第二次出图里混入上一版成品）
    try:
        same_dir = os.path.realpath(input_dir) == os.path.realpath(output_dir)
    except OSError:
        same_dir = False

    # 计算时间戳（若需要）
    timestamp_str = None
    if include_timestamp:
        timestamp_str = compute_timestamp(timestamp_source, input_dir, sort_by, reverse,
                                          skip_generated=same_dir)
        if timestamp_str is None:
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 生成输出文件名
    output_filename = generate_output_filename(
        base_name=output_basename,
        include_timestamp=include_timestamp,
        include_slice_type=include_slice_type,
        slice_type=slice_type,
        extension=extension,
        timestamp_str=timestamp_str,
        lang=lang
    )

    output_path = Path(output_dir) / output_filename

    # 避免同名文件被静默覆盖（#9）
    if output_path.exists():
        stem = output_path.stem
        suffix = output_path.suffix
        counter = 1
        while output_path.exists():
            output_path = Path(output_dir) / f"{stem}_{counter}{suffix}"
            counter += 1

    # 先取图片路径列表以确定总数（不加载像素），供流式切片使用
    try:
        image_paths = get_sorted_image_paths(input_dir, sort_by, reverse,
                                             skip_generated=same_dir)
    except Exception as e:
        raise Exception(f"{translator.tr('加载图片失败:')} {str(e)}")

    if not image_paths:
        # 输出目录与输入目录相同时，可能是目录里只有本工具此前生成的成品：
        # 这种情况下直接说“没有找到图片”会误导用户（文件明明在目录里）
        if same_dir:
            try:
                all_paths = get_sorted_image_paths(input_dir, sort_by, reverse)
            except Exception:
                all_paths = []
            if all_paths:
                raise Exception(translator.tr(
                    "输入目录中只有本工具生成的成品，请更换素材目录或指定其它输出目录"))
        raise Exception(translator.tr("输入目录中没有找到图片"))

    num_images = len(image_paths)

    # 进度回调
    if progress_callback:
        progress_callback(0)

    # 生成切片（流式：逐张加载、适配、处理、释放）
    result = None
    try:
        image_iter = iter_images(input_dir, sort_by, reverse, fit_strategy, fill_color, lang,
                                 skip_generated=same_dir)

        if slice_type == "vertical":
            result = create_vertical_slice(image_iter, position, linear, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "horizontal":
            result = create_horizontal_slice(image_iter, position, linear, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "circular_sector":
            result = create_circular_sector_slice(image_iter, linear, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "elliptical_sector":
            result = create_elliptical_sector_slice(image_iter, linear, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "elliptical_band":
            result = create_elliptical_band_slice(image_iter, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "rectangular_band":
            result = create_rectangular_band_slice(image_iter, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "circular_band":
            result = create_circular_band_slice(image_iter, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "vertical_s":
            result = create_vertical_s_slice(image_iter, position, linear, progress_callback=progress_callback, num_images=num_images)
        elif slice_type == "horizontal_s":
            result = create_horizontal_s_slice(image_iter, position, linear, progress_callback=progress_callback, num_images=num_images)
        else:
            raise ValueError(f"{translator.tr('未知切片类型:')} {slice_type}")

        # 检查 result 是否为 None
        if result is None:
            raise Exception(f"{translator.tr('切片生成函数返回了 None，可能是内存不足或算法错误')}")

    except OperationCancelled:
        # 用户主动取消：透传，不包装成生成失败
        raise
    except Exception as e:
        # 添加详细错误信息
        import traceback
        error_details = traceback.format_exc()
        raise Exception(f"{translator.tr('生成切片失败:')}\n{str(e)}\n{error_details}")

    # 保存图片：先写同目录临时文件再原子替换，避免中断/崩溃留下半个文件
    tmp_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    # 成品写入 EXIF Software 标记，供下次识别（输出目录==输入目录时排除自身成品）
    output_exif = build_output_exif()
    try:
        # 根据扩展名选择保存参数
        if extension in ['jpg', 'jpeg']:
            result.save(tmp_path, "JPEG", quality=100, subsampling=0, exif=output_exif)
        elif extension == 'png':
            result.save(tmp_path, "PNG", optimize=True, exif=output_exif)
        else:  # webp
            result.save(tmp_path, "WEBP", quality=95, exif=output_exif)
        os.replace(tmp_path, output_path)
    except Exception as e:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise Exception(f"{translator.tr('保存图片失败:')} {str(e)}")

    return str(output_path)
