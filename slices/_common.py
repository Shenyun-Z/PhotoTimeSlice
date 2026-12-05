from itertools import chain
import math
from typing import Callable, Iterable, Iterator, List, Optional, Tuple, Union

from PIL import Image

# 图片输入：列表 / 元组 / 任意迭代器（生成器流式输入）
ImageSource = Union[Iterable[Image.Image], List[Image.Image]]
# 进度回调：处理完第 current 张时调用
ProgressCallback = Optional[Callable[[int], None]]


def parse_position_fraction(position, default: float = 0.5) -> float:
    """把位置参数解析为 0.0~1.0 的比例，无法解析时回退 default。

    条带类切片的位置既接受 "left"/"center"/"right" 这类关键字，也接受
    0.0~1.0 的数值（含数字字符串）。None、空串、"nan"/"inf" 等取值一律
    回退默认位置，避免 float() 抛 TypeError/OverflowError 直接中断出图。
    """
    try:
        value = float(position)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(value):
        return default
    return min(1.0, max(0.0, value))


def iter_with_count(images: ImageSource, num_images: Optional[int] = None
                    ) -> Tuple[Iterator[Image.Image], int, Optional[Image.Image]]:
    """
    将图片输入规范化为统一的迭代模式。

    兼容：
      - 列表 / 元组（可通过 len 获取数量）
      - 生成器 / 任意迭代器（流式，需由调用方通过 num_images 提供数量，
        否则会收集全部元素以确定数量，失去流式意义）

    返回 (iterator, num_images, first)：
      - iterator 包含全部图片（first 在首）
      - num_images 为图片总数
      - first 为第一张图片（用于取基准尺寸）
    """
    it = iter(images)
    try:
        first = next(it)
    except StopIteration:
        return it, 0, None

    if num_images is None:
        if hasattr(images, '__len__'):
            num_images = len(images)
        else:
            rest = list(it)
            num_images = 1 + len(rest)
            # 注意：rest 不含 first，此处直接沿用 rest，
            # 否则末尾 chain([first], ...) 会把第一张图片重复计入
            it = iter(rest)

    return chain([first], it), num_images, first
