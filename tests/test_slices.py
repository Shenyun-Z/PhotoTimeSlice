"""切片算法测试：空输入、单图、覆盖完整性、接缝无黑缝、流式输入。"""
import numpy as np
import pytest
from PIL import Image

from slices import (_common, create_circular_band_slice, create_circular_sector_slice,
                    create_elliptical_band_slice, create_elliptical_sector_slice,
                    create_horizontal_s_slice, create_horizontal_slice,
                    create_rectangular_band_slice, create_slice, create_vertical_s_slice,
                    create_vertical_slice)

W, H, N = 240, 180, 6
COLORS = [((i * 40) % 256, 90 + i * 10, 180) for i in range(N)]


def imgs(n=N, size=(W, H)):
    return [Image.new("RGB", size, COLORS[i % len(COLORS)]) for i in range(n)]


@pytest.mark.parametrize("factory", [
    lambda im, **k: create_vertical_slice(im, position="center", **k),
    lambda im, **k: create_horizontal_slice(im, position="center", **k),
    lambda im, **k: create_circular_sector_slice(im, **k),
    lambda im, **k: create_elliptical_sector_slice(im, **k),
    lambda im, **k: create_elliptical_band_slice(im, **k),
    lambda im, **k: create_rectangular_band_slice(im, **k),
    lambda im, **k: create_circular_band_slice(im, **k),
    lambda im, **k: create_vertical_s_slice(im, position="center", **k),
    lambda im, **k: create_horizontal_s_slice(im, position="center", **k),
])
def test_empty_input_returns_placeholder(factory):
    out = factory([])
    assert out.size == (1, 1)


@pytest.mark.parametrize("fn", [create_vertical_slice, create_horizontal_slice, create_vertical_s_slice])
def test_empty_input_with_declared_count_does_not_crash(fn):
    """调用方声明数量但实际没有图片时也不能 AttributeError。"""
    out = fn([], position="center", num_images=10)
    assert out.size == (1, 1)


def test_single_image_vertical_returns_original():
    src = imgs(1)[0]
    out = create_vertical_slice([src], position="center")
    assert out.size == src.size


def test_vertical_stripes_are_contiguous_and_colored():
    """垂直条带按顺序铺满整图，且不出现黑缝。"""
    out = create_vertical_slice(imgs(), position="center")
    arr = np.asarray(out.convert("RGB"))
    assert arr.shape == (H, W, 3)
    assert int((arr.sum(axis=2) == 0).sum()) == 0
    # 每条的宽度应为 W / N，取每条中心像素比对颜色
    step = W / N
    for i in range(N):
        x = int(i * step + step / 2)
        assert tuple(arr[H // 2, x]) == COLORS[i]


def test_horizontal_stripes_have_no_gap():
    out = create_horizontal_slice(imgs(), position="top")
    arr = np.asarray(out.convert("RGB"))
    assert int((arr.sum(axis=2) == 0).sum()) == 0


@pytest.mark.parametrize("fn", [create_vertical_s_slice, create_horizontal_s_slice])
def test_s_curve_has_no_black_seam(fn):
    out = fn(imgs(n=6), position="center")
    arr = np.asarray(out.convert("RGB"))
    assert int((arr.sum(axis=2) == 0).sum()) == 0


def test_s_curve_linear_mode_covers_every_region():
    out = create_vertical_s_slice(imgs(n=4), position="center", linear=True)
    arr = np.asarray(out.convert("RGB"))
    assert int((arr.sum(axis=2) == 0).sum()) == 0


def test_band_outer_ring_covers_short_side():
    """同心环带最外圈应完整覆盖短边对应的内切区域（中心区域不留黑）。"""
    out = create_circular_band_slice(imgs())
    arr = np.asarray(out.convert("RGB"))
    r = min(W, H) // 2
    cy, cx = H // 2, W // 2
    yy, xx = np.ogrid[:H, :W]
    inside = ((yy - cy) ** 2 + (xx - cx) ** 2) < (r - 2) ** 2
    assert int((arr.sum(axis=2) == 0)[inside].sum()) == 0


def test_stream_input_with_num_images():
    """生成器输入 + 显式数量，模拟 cli 的流式加载路径。"""
    def gen():
        for img in imgs():
            yield img

    out = create_vertical_slice(gen(), position="center", num_images=N)
    assert out.size == (W, H)


def test_iter_with_count_from_list():
    it, n, first = _common.iter_with_count(imgs())
    assert n == N and first is not None
    assert len(list(it)) == N


def test_iter_with_count_materializes_generator_without_count():
    it, n, _ = _common.iter_with_count((img for img in imgs()))
    assert n == N
    assert len(list(it)) == N


def test_progress_callback_called_per_image():
    calls = []
    create_vertical_slice(imgs(), position="center", progress_callback=calls.append)
    assert calls == list(range(1, N + 1))


@pytest.mark.parametrize("bad_position", [None, "", "middle", "nan", "inf", [], 1.5, -0.5])
@pytest.mark.parametrize("fn", [create_vertical_slice, create_horizontal_slice])
def test_invalid_position_falls_back_to_center(fn, bad_position):
    """位置参数非法（None / 乱码 / 非有限值）时回退居中，不能抛异常中断出图。"""
    out = fn(imgs(), position=bad_position)
    assert out.size == (W, H)
    arr = np.asarray(out.convert("RGB"))
    assert int((arr.sum(axis=2) == 0).sum()) == 0


def test_position_fraction_helper():
    assert _common.parse_position_fraction("0.25") == pytest.approx(0.25)
    assert _common.parse_position_fraction(2.0) == 1.0
    assert _common.parse_position_fraction(-3) == 0.0
    assert _common.parse_position_fraction(None) == 0.5
    assert _common.parse_position_fraction("nan") == 0.5
    assert _common.parse_position_fraction(object(), default=0.3) == 0.3


@pytest.mark.parametrize("fn", [create_vertical_s_slice, create_horizontal_s_slice])
def test_s_curve_survives_zero_size_strip(fn):
    """图片很小而张数很多时条带取整为 0，不能越界崩溃（回归 IndexError）。"""
    tiny = [Image.new("RGB", (9, 7), COLORS[i % len(COLORS)]) for i in range(40)]
    out = fn(tiny, position="center")
    assert out.size == (9, 7)


@pytest.mark.parametrize("size", [(300, 60), (60, 300), (400, 400)])
@pytest.mark.parametrize("n", [3, 8, 15])
def test_s_curve_same_position_covers_every_pixel(size, n):
    """条带包围盒裁剪后仍必须铺满整幅（回归：包围盒外漏出黑底）。"""
    imgs = [Image.new("RGB", size, COLORS[i % len(COLORS)]) for i in range(n)]
    for fn in (create_horizontal_s_slice, create_vertical_s_slice):
        out = fn(imgs, position="center", linear=False)
        arr = np.asarray(out.convert("RGB"))
        assert int((arr.sum(axis=2) == 0).sum()) == 0, f"{fn.__name__} 有未覆盖像素"


@pytest.mark.parametrize("bad_position", [None, "", "nan", "inf", "middle"])
@pytest.mark.parametrize("fn", [create_vertical_s_slice, create_horizontal_s_slice])
def test_s_curve_invalid_position_falls_back(fn, bad_position):
    """S 型同一位置模式的非法位置也回退居中，与条带类切片一致。"""
    out = fn(imgs(), position=bad_position, linear=False)
    assert out.size == (W, H)


def test_ring_extent_helpers():
    """环带半径分布：单调递增、第 1 圈可见（≥1 像素）、最外圈恰好等于最大半径。"""
    assert _common.ring_extent(0, 6, 5, 100) == pytest.approx(5 + 95 * (1 / 6) ** 0.5)
    assert _common.ring_extent(5, 6, 5, 100) == pytest.approx(100)
    values = [_common.ring_extent(i, 8, 2, 90) for i in range(8)]
    assert values == sorted(values) and len(set(values)) == 8
    assert _common.inner_ring_extent(0) == 1
    assert _common.inner_ring_extent(19) == 1
    assert _common.inner_ring_extent(100) == 5


@pytest.mark.parametrize("fn", [create_circular_band_slice, create_elliptical_band_slice,
                                create_rectangular_band_slice, create_circular_sector_slice,
                                create_elliptical_sector_slice])
def test_ring_and_sector_survive_extreme_aspect_ratio(fn):
    """极扁/极窄素材下圆、椭圆类切片不能崩溃或改变画布尺寸。"""
    for size in [(1000, 2), (2, 1000), (1, 1), (3, 7)]:
        im = [Image.new("RGB", size, COLORS[i % len(COLORS)]) for i in range(4)]
        out = fn(im)
        assert out.size == size


# ===================== create_slice 统一调度 =====================
@pytest.mark.parametrize("slice_type,direct", [
    ("vertical", lambda im, **k: create_vertical_slice(im, "left", True, **k)),
    ("horizontal", lambda im, **k: create_horizontal_slice(im, "top", False, **k)),
    ("circular_sector", lambda im, **k: create_circular_sector_slice(im, True, **k)),
    ("elliptical_sector", lambda im, **k: create_elliptical_sector_slice(im, False, **k)),
    ("elliptical_band", lambda im, **k: create_elliptical_band_slice(im, **k)),
    ("rectangular_band", lambda im, **k: create_rectangular_band_slice(im, **k)),
    ("circular_band", lambda im, **k: create_circular_band_slice(im, **k)),
    ("vertical_s", lambda im, **k: create_vertical_s_slice(im, "left", True, **k)),
    ("horizontal_s", lambda im, **k: create_horizontal_s_slice(im, "top", False, **k)),
])
def test_create_slice_matches_direct_call(slice_type, direct):
    """统一调度入口传参与直接调用各切片函数逐像素一致（含 position/linear 语义）。"""
    position = "left" if slice_type.startswith("vertical") else "top"
    linear = slice_type in ("vertical", "circular_sector", "vertical_s")
    if slice_type.startswith("horizontal"):
        position, linear = "top", False
    out = create_slice(slice_type, imgs(), position=position, linear=linear, num_images=N)
    ref = direct(imgs(), num_images=N)
    assert out.size == ref.size
    assert out.tobytes() == ref.tobytes()


def test_create_slice_forwards_progress_and_num_images():
    seen = []
    create_slice("vertical", imgs(), progress_callback=seen.append, num_images=N)
    # 每个样本至少上报一次（首张可能从 0 开始）
    assert len(seen) >= N and seen[-1] >= N - 1


def test_create_slice_rejects_unknown_type():
    with pytest.raises(ValueError) as exc:
        create_slice("diagonal", imgs())
    assert "Unknown slice type" in str(exc.value)
