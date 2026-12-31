"""cli.run_timeslice 的端到端测试：9 种切片、格式白名单、防覆盖、进度回调。"""
import os

import pytest
from PIL import Image

import cli

SLICE_TYPES = [
    "vertical", "horizontal", "circular_sector", "elliptical_sector", "elliptical_band",
    "rectangular_band", "circular_band", "vertical_s", "horizontal_s",
]


@pytest.mark.parametrize("slice_type", SLICE_TYPES)
def test_each_slice_type_produces_image(slice_type, make_photos, out_dir):
    folder = make_photos(n=6, size=(240, 180))
    path = cli.run_timeslice(str(folder), str(out_dir), slice_type, extension="png",
                             output_basename=slice_type, lang="en")
    assert os.path.exists(path)
    with Image.open(path) as img:
        assert img.size == (240, 180)
        assert img.mode == "RGB"


@pytest.mark.parametrize("bad_ext", ["gif", "png/../../escaped", "../evil", "", "bmp", "jpg.exe"])
def test_rejects_disallowed_extensions(bad_ext, make_photos, out_dir):
    folder = make_photos(n=2)
    with pytest.raises(ValueError):
        cli.run_timeslice(str(folder), str(out_dir), "vertical", extension=bad_ext)


def test_extension_is_normalized(make_photos, out_dir):
    folder = make_photos(n=2)
    path = cli.run_timeslice(str(folder), str(out_dir), "vertical", extension=".PNG")
    assert path.endswith(".png")


def test_output_stays_inside_output_dir(make_photos, out_dir):
    folder = make_photos(n=2)
    path = cli.run_timeslice(str(folder), str(out_dir), "vertical")
    assert os.path.dirname(os.path.abspath(path)) == os.path.abspath(out_dir)


def test_existing_file_is_not_overwritten(make_photos, out_dir):
    folder = make_photos(n=2)
    first = cli.run_timeslice(str(folder), str(out_dir), "vertical", output_basename="dup")
    second = cli.run_timeslice(str(folder), str(out_dir), "vertical", output_basename="dup")
    assert first != second
    assert os.path.exists(first) and os.path.exists(second)
    assert os.path.basename(second).startswith("dup_1")


def test_no_temp_file_left_behind(make_photos, out_dir):
    folder = make_photos(n=2)
    cli.run_timeslice(str(folder), str(out_dir), "vertical", output_basename="atomic")
    assert not [n for n in os.listdir(out_dir) if n.endswith(".tmp")]


def test_progress_callback_reports_start_and_end(make_photos, out_dir):
    folder = make_photos(n=5)
    seen = []
    cli.run_timeslice(str(folder), str(out_dir), "vertical", progress_callback=seen.append)
    assert seen[0] == 0
    assert seen[-1] == 5


def test_empty_dir_raises(make_photos, out_dir, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(Exception):
        cli.run_timeslice(str(empty), str(out_dir), "vertical")


def test_missing_input_dir_raises(out_dir):
    with pytest.raises(Exception):
        cli.run_timeslice("/nonexistent/pts/input", str(out_dir), "vertical")


def test_unknown_slice_type_raises(make_photos, out_dir):
    folder = make_photos(n=2)
    with pytest.raises(Exception):
        cli.run_timeslice(str(folder), str(out_dir), "diagonal")


def test_filename_pieces(make_photos, out_dir):
    folder = make_photos(n=2)
    path = cli.run_timeslice(str(folder), str(out_dir), "vertical_s", output_basename="my_slice",
                             include_timestamp=True, include_slice_type=True, lang="en")
    name = os.path.basename(path)
    assert name.startswith("my_slice-")
    assert name.endswith(".jpg")


def test_generate_output_filename_sanitizes_base():
    name = cli.generate_output_filename("a/b", False, False, "vertical", "jpg")
    assert name == "a_b.jpg"


def test_same_input_output_dir_ignores_previous_output(make_photos, tmp_path):
    """输出目录与输入目录相同时，不能把上次生成的成品当成素材再切一次。"""
    folder = make_photos(n=3, size=(150, 120), dir_name="same")
    first = cli.run_timeslice(str(folder), str(folder), "vertical", extension="png")
    second = cli.run_timeslice(str(folder), str(folder), "vertical", extension="png")
    assert first != second
    with Image.open(first) as a, Image.open(second) as b:
        assert a.size == (150, 120)
        assert list(a.getdata()) == list(b.getdata())


def test_output_carries_software_marker(make_photos, out_dir):
    from utils import GENERATOR_SOFTWARE, SOFTWARE_TAG

    folder = make_photos(n=2)
    path = cli.run_timeslice(str(folder), str(out_dir), "vertical", extension="png")
    with Image.open(path) as img:
        assert img.getexif().get(SOFTWARE_TAG) == GENERATOR_SOFTWARE


@pytest.mark.parametrize("evil", ["../../evil", "../x/y", "vertical/../../x", "diagonal"])
def test_generate_output_filename_rejects_unknown_slice_type(evil):
    """slice_type 未校验时不可识别的值会原样进文件名，可造成路径穿越（CWE-22）。"""
    with pytest.raises(ValueError) as exc:
        cli.generate_output_filename("x", True, True, evil, "jpg", timestamp_str="20260101_000000")
    assert "Unknown slice type" in str(exc.value)
    with pytest.raises(ValueError):
        cli.generate_output_filename("x", False, False, evil, "jpg")


def test_generate_output_filename_sanitizes_timestamp_and_extension():
    name = cli.generate_output_filename("x", True, False, "vertical", "jpg",
                                        timestamp_str="../2026/evil")
    assert "/" not in name and "\\" not in name
    assert os.path.basename(name) == name
    assert name.endswith(".jpg")

    with pytest.raises(ValueError):
        cli.generate_output_filename("x", False, False, "vertical", "png/../../x")


def test_unknown_slice_type_is_rejected_before_creating_output_dir(make_photos, tmp_path):
    """未知切片类型应在触碰文件系统前就拒绝，不能留下空输出目录。"""
    folder = make_photos(n=2)
    out = tmp_path / "never_created"
    with pytest.raises(ValueError) as exc:
        cli.run_timeslice(str(folder), str(out), "../../evil", include_slice_type=True)
    assert "Unknown slice type" in str(exc.value)
    assert not out.exists()


def test_input_path_pointing_to_file_says_not_a_directory(make_photos, out_dir):
    folder = make_photos(n=1)
    a_file = sorted(folder.iterdir())[0]
    with pytest.raises(NotADirectoryError) as exc:
        cli.run_timeslice(str(a_file), str(out_dir), "vertical", lang="en")
    assert "not a directory" in str(exc.value)


def test_hostile_basename_and_type_never_escape_output_dir(make_photos, out_dir):
    folder = make_photos(n=2)
    path = cli.run_timeslice(str(folder), str(out_dir), "vertical",
                             output_basename="../../escape", include_timestamp=True,
                             include_slice_type=True, extension="png")
    assert os.path.dirname(os.path.abspath(path)) == os.path.abspath(out_dir)
    assert os.path.exists(path)


def test_extreme_aspect_ratio_photo_fits_end_to_end(tmp_path, out_dir):
    """第二张是 4000×1 的细长图：scale_center 适配曾崩溃，导致整次出图失败。"""
    folder = tmp_path / "mixed_aspect"
    folder.mkdir()
    Image.new("RGB", (120, 80), (200, 0, 0)).save(folder / "01.jpg")
    Image.new("RGB", (4000, 1), (0, 200, 0)).save(folder / "02.jpg")
    path = cli.run_timeslice(str(folder), str(out_dir), "horizontal", extension="png")
    with Image.open(path) as img:
        assert img.size == (120, 80)


@pytest.mark.parametrize("kwargs,keyword", [
    ({"sort_by": "bogus"}, "sort"),
    ({"timestamp_source": "bogus"}, "timestamp source"),
    ({"fit_strategy": "bogus"}, "fit strategy"),
])
def test_invalid_enum_options_raise_before_touching_disk(kwargs, keyword, make_photos, tmp_path):
    """排序/时间戳来源/适配策略拼错时必须报错，不能静默走默认。"""
    folder = make_photos(n=2)
    out = tmp_path / "never_created_enum"
    with pytest.raises(ValueError) as exc:
        cli.run_timeslice(str(folder), str(out), "vertical", lang="en", **kwargs)
    assert keyword in str(exc.value).lower()
    assert not out.exists()


def test_validation_helpers_accept_valid_values():
    assert cli.validate_sort_by("name") == "name"
    assert cli.validate_timestamp_source("composition") == "composition"
    assert cli.validate_fit_strategy("stretch") == "stretch"


def test_slice_failure_raises_short_timeslice_error_with_detail(tmp_path, out_dir):
    """切片失败：str(e) 只含简短原因，完整 traceback 放在 .detail（不刷屏 GUI 对话框）。"""
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / "bad.jpg").write_bytes(b"this is not a jpeg")
    with pytest.raises(cli.TimesliceError) as exc:
        cli.run_timeslice(str(folder), str(out_dir), "vertical", lang="en")
    message = str(exc.value)
    assert "Traceback" not in message
    assert "Traceback" in exc.value.detail
    assert "generate slice" in message.lower()


def test_fit_none_size_mismatch_is_timeslice_error(tmp_path, out_dir):
    from utils import FIT_NONE

    folder = tmp_path / "mismatch"
    folder.mkdir()
    Image.new("RGB", (120, 80)).save(folder / "01.jpg")
    Image.new("RGB", (80, 120)).save(folder / "02.jpg")
    with pytest.raises(cli.TimesliceError) as exc:
        cli.run_timeslice(str(folder), str(out_dir), "vertical", fit_strategy=FIT_NONE,
                          lang="en")
    assert "Traceback" not in str(exc.value)
    assert "Traceback" in exc.value.detail
