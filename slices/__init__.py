from typing import Callable, Optional

from .vertical_slice import create_vertical_slice
from .horizontal_slice import create_horizontal_slice
from .circular_sector_slice import create_circular_sector_slice
from .elliptical_sector_slice import create_elliptical_sector_slice
from .elliptical_band_slice import create_elliptical_band_slice
from .rectangular_band_slice import create_rectangular_band_slice
from .circular_band_slice import create_circular_band_slice
from .vertical_s_slice import create_vertical_s_slice
from .horizontal_s_slice import create_horizontal_s_slice

# slice_type -> (切片函数, 参数签名)
#   position_linear: (images, position, linear, ...)
#   linear:          (images, linear, ...)
#   plain:           (images, ...)
_SLICE_SPEC = {
    'vertical': (create_vertical_slice, 'position_linear'),
    'horizontal': (create_horizontal_slice, 'position_linear'),
    'vertical_s': (create_vertical_s_slice, 'position_linear'),
    'horizontal_s': (create_horizontal_s_slice, 'position_linear'),
    'circular_sector': (create_circular_sector_slice, 'linear'),
    'elliptical_sector': (create_elliptical_sector_slice, 'linear'),
    'elliptical_band': (create_elliptical_band_slice, 'plain'),
    'rectangular_band': (create_rectangular_band_slice, 'plain'),
    'circular_band': (create_circular_band_slice, 'plain'),
}


def create_slice(slice_type: str, images, position: str = "center", linear: bool = False,
                 progress_callback: Optional[Callable[[int], None]] = None,
                 num_images: Optional[int] = None):
    """按 slice_type 调度对应切片函数。

    cli.run_timeslice 与 GUI 预览共用这一份分发逻辑，避免两处各自维护
    一份 if/elif 分支链时漏改参数。
    未知类型抛出 ValueError（消息带 "Unknown slice type" 前缀，兼容既有断言）。
    """
    entry = _SLICE_SPEC.get(slice_type)
    if entry is None:
        raise ValueError(f"Unknown slice type: {slice_type}")
    creator, kind = entry
    kwargs = {'progress_callback': progress_callback, 'num_images': num_images}
    if kind == 'position_linear':
        return creator(images, position, linear, **kwargs)
    if kind == 'linear':
        return creator(images, linear, **kwargs)
    return creator(images, **kwargs)


__all__ = [
    'create_slice',
    'create_vertical_slice',
    'create_horizontal_slice',
    'create_circular_sector_slice',
    'create_elliptical_sector_slice',
    'create_elliptical_band_slice',
    'create_rectangular_band_slice',
    'create_circular_band_slice',
    'create_vertical_s_slice',
    'create_horizontal_s_slice'
]
