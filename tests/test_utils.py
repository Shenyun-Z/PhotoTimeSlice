"""utils 模块的测试：目录发现、排序、文件名清洗、尺寸适配、时间戳。"""
import os

import pytest
from PIL import Image

import utils


def test_discovers_uppercase_suffixes(make_photos):
    """大小写不敏感：.JPG / .PNG 也要被发现（相机常输出大写后缀）。"""
    folder = make_photos(n=3, suffix=".JPG", dir_name="upper")
    paths = utils.get_sorted_image_paths(folder)
    assert len(paths) == 3
    assert all(p.suffix == ".JPG" for p in paths)


def test_mixed_suffixes_and_ignores_non_images(make_photos):
    folder = make_photos(n=2, suffix=".jpg", dir_name="mixed")
    Image.new("RGB", (8, 8)).save(folder / "SECOND.PNG")
    (folder / "notes.txt").write_text("hello", encoding="utf-8")
    (folder / "subdir.jpg").mkdir()
    paths = utils.get_sorted_image_paths(folder)
    names = sorted(p.name for p in paths)
    assert names == ["IMG_000.jpg", "IMG_001.jpg", "SECOND.PNG"]


def test_natural_sort_and_reverse(make_photos):
    folder = make_photos(n=12, suffix=".jpg", dir_name="sorted")
    paths = utils.get_sorted_image_paths(folder)
    assert [p.name for p in paths][:3] == ["IMG_000.jpg", "IMG_001.jpg", "IMG_002.jpg"]
    assert [p.name for p in utils.get_sorted_image_paths(folder, reverse=True)][0] == "IMG_011.jpg"


def test_natural_sort_key_numeric_order():
    names = ["IMG_10.jpg", "IMG_2.jpg", "IMG_1.jpg"]
    assert sorted(names, key=utils.natural_sort_key) == ["IMG_1.jpg", "IMG_2.jpg", "IMG_10.jpg"]


def test_missing_dir_returns_empty():
    assert utils.get_sorted_image_paths("/nonexistent/path/for/pts") == []


@pytest.mark.parametrize("raw,expected", [
    ("a/b:c*d", "a_b_c_d"),
    ("  spaced  ", "spaced"),
    ("CON", "_CON"),
    ("con.txt", "_con.txt"),
    ("AUX .png", "_AUX .png"),
    ("nul", "_nul"),
    ("CONSOLE", "CONSOLE"),
    ("", "timeslice"),
    ("...", "timeslice"),
])
def test_sanitize_filename(raw, expected):
    assert utils.sanitize_filename(raw) == expected


def test_sanitize_filename_reserved_name_includes_extension():
    """Windows 上 "con.txt" / "aux .png" 同样被当作设备名：基名判定 + 前缀下划线。"""
    for raw in ("CON.txt", "aux .png", "Com1", "LPT1.tar.gz"):
        cleaned = utils.sanitize_filename(raw)
        stem = cleaned.split(".", 1)[0].strip().upper()
        assert stem not in utils.WINDOWS_RESERVED_NAMES, cleaned
        # 生成的完整文件名（含扩展名）在 Windows 上不再是保留设备名
        assert cleaned.startswith("_")


def test_missing_file_time_helpers_return_zero(tmp_path):
    missing = tmp_path / "gone.jpg"
    assert utils.get_file_creation_time(missing) == 0.0
    assert utils.get_file_modification_time(missing) == 0.0


def test_compute_timestamp_rejects_unknown_source(make_photos):
    folder = make_photos(n=2)
    with pytest.raises(ValueError) as exc:
        utils.compute_timestamp("bogus", str(folder), lang="en")
    assert "Unsupported timestamp source" in str(exc.value)


def test_sort_and_timestamp_constants_cover_public_contract():
    assert utils.SORT_OPTIONS == ('name', 'created_time', 'modified_time')
    assert utils.TIMESTAMP_SOURCES == ('composition', 'first_capture', 'last_capture',
                                       'first_modified', 'last_modified')


def test_open_image_single_max_side_downsamples_jpeg(tmp_path):
    """预览传 max_side 时 JPEG 应在解码阶段降采样（draft），而非先解全尺寸再缩。"""
    path = tmp_path / "big.jpg"
    Image.new("RGB", (1200, 900), (10, 20, 30)).save(path, quality=90)
    full = utils.open_image_single(path)
    assert full.size == (1200, 900)

    small = utils.open_image_single(path, max_side=64)
    # draft 取 2×max_side 目标：解码结果的宽高应远小于原图，且不小于 2×max_side 附近
    assert small.size[0] <= 400 and small.size[1] <= 400
    assert abs(small.size[0] / small.size[1] - 4 / 3) < 0.02
    assert small.getpixel((10, 10))[:3] == (10, 20, 30)


def test_open_image_single_max_side_works_for_png(tmp_path):
    """不支持 draft 的格式传 max_side 也应正常打开（draft 为 no-op）。"""
    path = tmp_path / "pic.png"
    Image.new("RGB", (800, 600), (200, 100, 50)).save(path)
    img = utils.open_image_single(path, max_side=64)
    assert img.size == (800, 600)


def test_sanitize_filename_caps_length():
    """超长基础名必须被截断，否则拼上时间戳/类型后会触发 [Errno 36] 文件名过长。"""
    name = utils.sanitize_filename("长" * 150)
    assert 0 < len(name.encode("utf-8")) <= utils.MAX_FILENAME_BYTES
    assert len(name) <= utils.MAX_FILENAME_CHARS
    # 截断点落在完整字符边界上
    assert name == "长" * len(name)


def test_truncate_filename_keeps_ascii_intact():
    assert utils.truncate_filename("abc", max_chars=10, max_bytes=10) == "abc"
    mixed = utils.truncate_filename("ab中文cd", max_chars=10, max_bytes=9)
    assert mixed == "ab中文c"
    # 8 字节恰好落在“文”之后，再少 1 字节则应退回整字符
    assert utils.truncate_filename("ab中文cd", max_chars=10, max_bytes=8) == "ab中文"
    assert utils.truncate_filename("ab中文cd", max_chars=10, max_bytes=7) == "ab中"


def test_fit_image_strategies():
    src = Image.new("RGB", (400, 300))
    assert utils.fit_image(src, (200, 200), utils.FIT_STRETCH).size == (200, 200)
    assert utils.fit_image(src, (200, 200), utils.FIT_CROP_CENTER).size == (200, 200)
    out = utils.fit_image(src, (200, 200), utils.FIT_SCALE_CENTER, (255, 0, 0))
    assert out.size == (200, 200)
    # 4:3 缩放进 200x200 后上下会补红边
    assert out.getpixel((2, 2)) == (255, 0, 0)


def test_fit_none_rejects_mismatched_size():
    src = Image.new("RGB", (400, 300))
    with pytest.raises(ValueError):
        utils.fit_image(src, (200, 200), utils.FIT_NONE)


def test_fit_image_same_size_returns_input():
    src = Image.new("RGB", (10, 10))
    assert utils.fit_image(src, (10, 10)) is src


def test_iter_images_streams_and_fits(make_photos):
    folder = make_photos(n=4, size=(240, 180))
    imgs = list(utils.iter_images(folder))
    assert len(imgs) == 4
    assert all(img.size == (240, 180) for img in imgs)


def test_iter_images_missing_dir_raises():
    with pytest.raises(FileNotFoundError):
        next(utils.iter_images("/nonexistent/pts/dir"))


def test_compute_timestamp_composition_shape(make_photos):
    folder = make_photos(n=2)
    ts = utils.compute_timestamp("composition", str(folder))
    assert len(ts) == 15 and ts[8] == "_" and ts.replace("_", "").isdigit()


def test_compute_timestamp_falls_back_to_mtime(make_photos):
    folder = make_photos(n=2)
    ts = utils.compute_timestamp("first_modified", str(folder))
    expected = utils.format_timestamp(
        __import__("datetime").datetime.fromtimestamp(utils.get_file_modification_time(
            utils.get_sorted_image_paths(folder)[0])))
    assert ts == expected


def test_exif_capture_time_absent(make_photos):
    folder = make_photos(n=1)
    assert utils.get_exif_capture_time(utils.get_sorted_image_paths(folder)[0]) is None


def test_exif_orientation_is_applied(tmp_path):
    """手机竖拍照片（像素横放 + Orientation=6）应按方向摆正，否则切片会“躺倒”。"""
    path = tmp_path / "portrait.jpg"
    img = Image.new("RGB", (200, 100), (200, 0, 0))
    exif = img.getexif()
    exif[0x0112] = 6
    img.save(path, exif=exif)
    assert utils.open_image_single(path).size == (100, 200)


def test_no_orientation_tag_keeps_size(make_photos):
    folder = make_photos(n=1, size=(240, 180))
    assert utils.open_image_single(utils.get_sorted_image_paths(folder)[0]).size == (240, 180)


def test_output_marker_and_skip_generated(make_photos, tmp_path):
    """成品带 EXIF Software 标记；skip_generated 时不应被当作素材。"""
    import cli

    folder = make_photos(n=2, size=(80, 60), dir_name="marked")
    saved = cli.run_timeslice(str(folder), str(tmp_path / "out_marked"), "vertical",
                              extension="png")
    assert utils.is_generated_output(saved) is True
    assert utils.is_generated_output(utils.get_sorted_image_paths(folder)[0]) is False
    out_paths = utils.get_sorted_image_paths(tmp_path / "out_marked")
    assert utils.get_sorted_image_paths(tmp_path / "out_marked", skip_generated=True) == []
    assert len(out_paths) == 1


@pytest.mark.parametrize("size", [(5000, 1), (1, 5000), (10000, 3), (3, 10000)])
def test_fit_image_extreme_aspect_ratio_scale_center(size):
    """极端长宽比缩进小画布时短边取整为 0，resize 曾报 'height and width must be > 0'。"""
    src = Image.new("RGB", size, (255, 0, 0))
    out = utils.fit_image(src, (100, 100), utils.FIT_SCALE_CENTER, (0, 255, 0))
    assert out.size == (100, 100)
    # 内容应有一条至少 1 像素的细线，其余补边色；不能整幅都是补边（等于没画）
    content_pixels = sum(1 for px in out.getdata() if px == (255, 0, 0))
    assert content_pixels >= 1
    assert out.getpixel((0, 0)) == (0, 255, 0)


@pytest.mark.parametrize("target", [(100, 100), (101, 99), (240, 180)])
@pytest.mark.parametrize("size", [(4, 3), (3, 4), (13, 11), (999, 1), (1, 999), (5000, 1)])
def test_fit_image_crop_center_fills_target_without_padding(target, size):
    """crop_center 输出必须恰好是目标尺寸，且整幅都是内容（取整不得把裁切框推出图外补黑）。"""
    src = Image.new("RGB", size, (255, 0, 0))
    out = utils.fit_image(src, target, utils.FIT_CROP_CENTER)
    assert out.size == target
    for corner in ((0, 0), (target[0] - 1, 0), (0, target[1] - 1),
                   (target[0] - 1, target[1] - 1)):
        assert out.getpixel(corner) == (255, 0, 0), f"corner {corner} 被补边"


def test_ensure_input_dir_reports_missing_and_not_a_directory(tmp_path):
    """输入路径不存在 / 不是目录时要给出各自的明确报错，而不是笼统的“没有找到图片”。"""
    with pytest.raises(FileNotFoundError) as exc:
        utils.ensure_input_dir(tmp_path / "nope", lang="en")
    assert "does not exist" in str(exc.value)

    a_file = tmp_path / "photo.jpg"
    a_file.write_bytes(b"x")
    with pytest.raises(NotADirectoryError) as exc:
        utils.ensure_input_dir(a_file, lang="en")
    assert "not a directory" in str(exc.value)
    assert "photo.jpg" in str(exc.value)

    ok_dir = tmp_path / "ok"
    ok_dir.mkdir()
    utils.ensure_input_dir(ok_dir)  # 不抛异常


def test_iter_images_on_file_raises_not_a_directory(tmp_path):
    a_file = tmp_path / "single.jpg"
    Image.new("RGB", (8, 8)).save(a_file)
    with pytest.raises(NotADirectoryError):
        next(utils.iter_images(a_file, lang="en"))
