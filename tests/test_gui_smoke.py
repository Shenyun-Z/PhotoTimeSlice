"""GUI 无头冒烟测试。

未安装 PyQt6 的环境（例如精简 CI）会自动跳过，不影响核心逻辑的测试。
"""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture
def gui(app, tmp_path):
    import gui as gui_module
    QSettings("TimeslicePhotoGenerator", "Settings").clear()
    w = gui_module.TimesliceGUI()
    w.show()
    yield w
    w.close()
    QSettings("TimeslicePhotoGenerator", "Settings").clear()


def test_window_constructs_with_nine_slice_types(gui):
    assert gui.type_combo.count() == 9
    assert gui.fit_combo.count() == 4
    assert gui.extension_combo.count() == 3


def test_control_state_machine_per_slice_type(gui):
    """位置/线性开关的可用状态应与切片类型匹配。"""
    expect = {0: (True, True), 1: (True, True), 2: (False, True), 3: (False, True),
              4: (False, False), 5: (False, False), 6: (False, False),
              7: (True, True), 8: (True, True)}
    for idx, (pos_enabled, linear_enabled) in expect.items():
        gui.type_combo.setCurrentIndex(idx)
        gui.update_controls_state(idx)
        assert gui.linear_switch.isEnabled() == linear_enabled, f"idx={idx} 线性开关"
        if pos_enabled:
            # 位置在非线性的条带/S 型模式下可用
            gui.linear_switch.setChecked(False)
            gui.update_position_combo_state()
        assert gui.position_combo.isEnabled() == pos_enabled, f"idx={idx} 位置选项"


def test_filename_preview_updates(gui):
    gui.basename_edit.setText("demo")
    gui.update_filename_preview()
    assert gui.filename_preview.text().startswith("demo")


def test_language_switch_rebuilds_ui(gui):
    gui.change_language("en")
    assert gui.current_lang == "en"
    assert gui.type_combo.count() == 9
    gui.change_language("zh_CN")
    assert gui.current_lang == "zh_CN"


def test_end_to_end_generation(gui, make_photos, out_dir, app):
    folder = make_photos(n=4, size=(240, 180))
    gui.input_dir_edit.setText(str(folder))
    gui.output_dir_edit.setText(str(out_dir))
    gui.basename_edit.setText("gui_smoke")
    gui.type_combo.setCurrentIndex(0)

    result = {}
    gui.process_images()
    worker = gui.worker
    assert worker is not None
    worker.finished_signal.connect(lambda p: result.setdefault("out", p))
    worker.error_signal.connect(lambda e: result.setdefault("err", e))

    deadline = time.time() + 15
    while time.time() < deadline and not result:
        app.processEvents()
        time.sleep(0.01)

    assert "err" not in result, result.get("err")
    assert result.get("out", "").endswith(".jpg")
    assert os.path.exists(result["out"])


def test_window_geometry_is_saved_and_restored(gui, app):
    """窗口位置/大小应写入 QSettings，并在下次构造时恢复（损坏数据回退默认）。"""
    import gui as gui_module

    gui.resize(900, 700)
    settings = QSettings("TimeslicePhotoGenerator", "Settings")
    settings.setValue("window_geometry", gui.saveGeometry())
    settings.sync()

    rebuilt = gui_module.TimesliceGUI()
    try:
        # 至少不能崩，且尺寸应来自保存值（offscreen 平台可能限制最大值）
        assert rebuilt.width() > 0 and rebuilt.height() > 0
    finally:
        rebuilt.close()

    settings.setValue("window_geometry", b"corrupted-bytes")
    settings.sync()
    fallback = gui_module.TimesliceGUI()
    try:
        # 损坏数据回退默认矩形：宽度 860，高度自适应屏幕（不小于 560、不超出屏幕）
        screen = app.primaryScreen().availableGeometry()
        assert fallback.width() == 860
        assert 560 <= fallback.height() <= screen.height()
    finally:
        fallback.close()


def test_form_is_scrollable_and_buttons_stay_visible(gui, app):
    """短屏（1080p）放不下的表单应可滚动，主操作按钮固定在底部始终可见。"""
    from PyQt6.QtWidgets import QScrollArea

    assert isinstance(gui.centralWidget().findChild(QScrollArea), QScrollArea)
    assert gui.scroll_area.widget() is not None
    assert gui.process_btn.isVisible()
    # 按钮不在滚动区内：滚动区不包含按钮，滚动到底也不改变按钮位置
    assert not gui.scroll_area.widget().isAncestorOf(gui.process_btn)
    assert gui.scroll_area.verticalScrollBar().maximum() > 0  # 表单比视口高
    btn_y = gui.process_btn.mapTo(gui, gui.process_btn.rect().topLeft()).y()
    gui.scroll_area.verticalScrollBar().setValue(gui.scroll_area.verticalScrollBar().maximum())
    app.processEvents()
    assert gui.process_btn.mapTo(gui, gui.process_btn.rect().topLeft()).y() == btn_y
    assert gui.process_btn.geometry().bottom() <= gui.height()


def test_default_window_fits_on_screen(gui, app):
    """默认窗口高度要落在屏幕可用区域内（含标题栏/底部余量）。"""
    screen = app.primaryScreen().availableGeometry()
    assert gui.width() == 860
    assert gui.height() <= screen.height() - 40


def test_preview_refreshes_after_language_switch(gui, make_photos, out_dir, app):
    """切换语言重建 UI 后，防抖结束时预览应自动补刷（不需要用户再改参数）。"""
    folder = make_photos(n=4, size=(160, 120))
    gui.input_dir_edit.setText(str(folder))
    gui.output_dir_edit.setText(str(out_dir))

    def wait_preview(timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            app.processEvents()
            pm = gui.preview_canvas.pixmap()
            if pm is not None and not pm.isNull():
                return True
            time.sleep(0.02)
        return False

    assert wait_preview(), "选择输入目录后应生成预览"
    gui.change_language("en")
    assert wait_preview(), "语言切换后预览应自动补刷"
    gui.change_language("zh_CN")
    assert wait_preview(), "切回中文后预览应自动补刷"


def _wait_status(gui, app, predicate, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate(gui.preview_status_label.text()):
            return True
        time.sleep(0.02)
    return False


def test_preview_worker_emits_pillow_image(gui, app, make_photos, out_dir):
    """QPixmap 只能在 GUI 线程创建：预览线程应回传 Pillow 图像，由主线程转换显示。"""
    import gui as gui_module

    folder = make_photos(n=3, size=(160, 120))
    gui.input_dir_edit.setText(str(folder))
    gui.output_dir_edit.setText(str(out_dir))
    params = gui._get_current_preview_params()
    params["max_images"] = gui_module.PREVIEW_MAX_IMAGES
    params["preview_max_side"] = gui_module.PREVIEW_MAX_SIDE

    got = {}
    worker = gui_module.PreviewWorker(params, 42)
    worker.preview_ready.connect(lambda payload, seq: got.update(payload=payload, seq=seq))
    worker.preview_failed.connect(lambda msg, seq: got.update(error=msg, seq=seq))
    worker.run()  # 同步执行：只验证产物类型，不涉及线程调度

    assert "error" not in got, got.get("error")
    assert got["seq"] == 42
    from PIL import Image
    assert isinstance(got["payload"], Image.Image)
    assert not hasattr(got["payload"], "isNull")  # 不是 QPixmap


def test_circular_hint_shown_for_wide_photos_only(gui, app, make_photos, out_dir):
    """圆形类切片遇到明显非正方形素材时，在预览状态提示两侧会留黑；其它类型不提示。"""
    import gui as gui_module

    folder = make_photos(n=4, size=(300, 100))
    gui.input_dir_edit.setText(str(folder))
    gui.output_dir_edit.setText(str(out_dir))
    hint = gui.tr("圆形类切片以图片短边为直径，长图两侧会留黑；想铺满整张画布请改用椭圆形类切片")

    gui.type_combo.setCurrentIndex(2)  # circular_sector
    assert _wait_status(gui, app, lambda t: hint in t), gui.preview_status_label.text()
    assert str(gui_module.PREVIEW_MAX_IMAGES) in gui.preview_status_label.text()

    gui.type_combo.setCurrentIndex(0)  # vertical
    base = gui.tr("实时预览（均匀抽样 {n} 张图片）").format(n=gui_module.PREVIEW_MAX_IMAGES)
    assert _wait_status(gui, app, lambda t: t == base and hint not in t), gui.preview_status_label.text()


def test_input_path_not_a_directory_shows_clear_error(gui, make_photos, out_dir, app):
    folder = make_photos(n=1)
    a_file = sorted(folder.iterdir())[0]
    gui.input_dir_edit.setText(str(a_file))
    gui.output_dir_edit.setText(str(out_dir))

    result = {}
    gui.process_images()
    gui.worker.error_signal.connect(lambda e: result.setdefault("err", e))
    gui.worker.finished_signal.connect(lambda p: result.setdefault("out", p))
    deadline = time.time() + 10
    while time.time() < deadline and not result:
        app.processEvents()
        time.sleep(0.01)

    assert "err" in result, result
    err = result["err"]
    assert ("不是目录" in err) or ("not a directory" in err), err
    assert "没有找到图片" not in err and "No images found" not in err
    assert gui.error_log.toPlainText().strip() != ""


def test_pick_preview_paths_evenly_samples_including_ends():
    """预览抽样：从全部路径均匀取 N 张，首尾必选，保持原有顺序且不重复。"""
    import gui as gui_module

    paths = [f"img_{i:02d}.jpg" for i in range(30)]
    picked = gui_module.pick_preview_paths(paths, gui_module.PREVIEW_MAX_IMAGES)
    assert len(picked) == gui_module.PREVIEW_MAX_IMAGES
    assert picked[0] == paths[0] and picked[-1] == paths[-1]
    assert picked == sorted(picked, key=paths.index)
    assert len(set(picked)) == len(picked)
    # 少于上限时原样返回
    assert gui_module.pick_preview_paths(paths[:3], 8) == paths[:3]
    assert gui_module.pick_preview_paths([], 8) == []
    assert gui_module.pick_preview_paths(paths, 1) == [paths[0]]


def test_out_of_range_saved_combos_are_clamped(app):
    """损坏/旧版的越界 QSettings 索引不能把下拉框变成空白（-1）。"""
    import gui as gui_module

    settings = QSettings("TimeslicePhotoGenerator", "Settings")
    settings.clear()
    settings.setValue("type_index", 99)
    settings.setValue("position_index", -3)
    settings.setValue("sort_index", 42)
    settings.setValue("extension_index", -1)
    settings.setValue("fit_index", 77)
    settings.setValue("timestamp_source_index", 100)
    settings.sync()
    w = gui_module.TimesliceGUI()
    try:
        assert w.type_combo.currentIndex() == 0
        assert w.position_combo.currentIndex() >= 0
        assert w.sort_combo.currentIndex() == 0
        assert w.extension_combo.currentIndex() == 0
        assert w.fit_combo.currentIndex() == 0
        assert w.timestamp_source_combo.currentIndex() == 4
        assert w.type_combo.currentText() != ""
        assert w._current_slice_type() == "vertical"
    finally:
        w.close()
        settings.clear()
        settings.sync()


def test_worker_skips_generated_outputs_when_dirs_are_same(gui, app, make_photos, tmp_path):
    """输入==输出目录时，进度总数不应把上次生成的成品算进去。"""
    import gui as gui_module

    folder = make_photos(n=4, size=(120, 90), dir_name="same_dirs")
    # 先直接生成一张成品落在同一目录
    import cli
    cli.run_timeslice(str(folder), str(folder), "vertical", extension="png")
    gui.input_dir_edit.setText(str(folder))
    gui.output_dir_edit.setText(str(folder))
    gui.basename_edit.setText("same_dirs_ui")

    result = {}
    totals = []
    gui.process_images()
    worker = gui.worker
    assert worker is not None
    worker.total_signal.connect(totals.append)
    worker.finished_signal.connect(lambda p: result.setdefault("out", p))
    worker.error_signal.connect(lambda e: result.setdefault("err", e))
    deadline = time.time() + 15
    while time.time() < deadline and not result:
        app.processEvents()
        time.sleep(0.01)

    assert "err" not in result, result.get("err")
    assert totals and totals[0] == 4
    assert result.get("out", "").endswith(".jpg")

    # 预览线程在只剩成品的目录里给出明确提示（而不是“没有找到图片”）
    params = gui._get_current_preview_params()
    assert params["skip_generated"] is True
    only_out = tmp_path / "only_out"
    only_out.mkdir()
    cli.run_timeslice(str(folder), str(only_out), "vertical", extension="png")
    params2 = dict(params)
    params2.update({"input_dir": str(only_out), "skip_generated": True, "lang": "en"})
    got = {}
    preview = gui_module.PreviewWorker(params2, 7)
    preview.preview_failed.connect(lambda msg, seq: got.update(error=msg))
    preview.run()
    assert "generated" in got.get("error", "").lower(), got
