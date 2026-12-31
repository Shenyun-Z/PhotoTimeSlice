# 更新日志

> 版本号自 v5.0 起统一以 5 开头，此后按次版本递增（v5.1、v5.2、v5.3、v5.4、v5.5、v5.6 …）。

## v5.8 — 2026-12-31

### 修复
- **Windows 保留设备名清理不彻底**：`sanitize_filename("CON")` 只加后缀（`CON_`），但 `CON.txt` 的基名
  仍是 `CON`；`"aux .png"`（基名带空格）也没识别。现在按第一个点之前的基名（去首尾空白）判定，
  命中时整体前置下划线（`_CON` / `_con.txt` / `_AUX .png`）。
- **枚举参数拼错时静默走默认**：`run_timeslice()` 未校验 `sort_by` / `timestamp_source` / `fit_strategy`，
  `sort_by="bogus"` 会静默按文件名排、`timestamp_source="bogus"` 静默当成最后修改时间、
  `fit_strategy="bogus"` 在尺寸一致时甚至能跑通。现新增 `validate_sort_by()` /
  `validate_timestamp_source()` / `validate_fit_strategy()`，入口在触碰文件系统前抛 `ValueError`（带翻译）；
  `utils.SORT_OPTIONS` / `TIMESTAMP_SOURCES` 收敛合法取值，`utils.compute_timestamp()` 遇未知来源也改为抛错。
- **输入目录==输出目录时进度条总数偏大**：`TimesliceWorker` 统计总数时没传 `skip_generated`，
  会把上次生成的成品算进去；`process_images()` 参数补上 `skip_generated`，Worker 统计与实际处理数一致，
  仅含成品的目录也改为与 `cli.py` 一致的专用提示（预览线程同步补上）。
- **损坏/旧版设置把下拉框变空白**：`QSettings` 里残留越界索引（如 `type_index=99`、`-5`）时
  `QComboBox.setCurrentIndex()` 会把当前索引置为 `-1`、显示空白，按文本反查内部类型会静默退回默认。
  新增 `_clamp_combo_index()`，`_load_ui_settings()` / `_restore_ui_state()` 的全部下拉框索引统一回夹。
- **排序期间文件消失会中断出图**：`get_file_creation_time()` / `get_file_modification_time()` /
  `compute_timestamp()` 里的 `os.path.getmtime()` 抛 `OSError` 时未处理；现分别回退 `0.0` / `None`。
- **错误对话框被完整 traceback 刷屏**：`run_timeslice()` 原来把 `traceback.format_exc()` 拼进异常文本，
  GUI 错误日志显示整屏调用栈。现抛 `cli.TimesliceError`：`str(e)` 只含简短原因，完整 traceback
  保存在 `.detail`（调试用，不进入界面）。

### 新增
- **预览均匀抽样**：以前只取前 8 张，环形切片只看得到最内几圈、线性切片只看得到前段。新增
  `gui.pick_preview_paths()` 从全部素材均匀抽取 `PREVIEW_MAX_IMAGES` 张（首尾必选），状态栏文案
  改为「实时预览（均匀抽样 {n} 张图片）」/ 英文对应（旧「使用前 {n} 张图片」条目已移除）。
- **预览 JPEG 解码降采样**：`open_image_single()` 新增可选 `max_side`，在像素上限检查之后调用
  `Image.draft()`；`PreviewWorker` 传 `PREVIEW_MAX_SIDE`，大图缩略图不再先解全尺寸。
  本机 6000×4000 JPEG 出 320px 缩略图：全尺寸解码 66.2 ms → draft 16.4 ms（同条件 3 次均值）。

### 工程
- 新增统一调度 `slices.create_slice(slice_type, images, ...)`（单张 `_SLICE_SPEC` 表，按
  position_linear / linear / plain 三种签名转发）；`cli.run_timeslice()` 与 `gui.PreviewWorker`
  共用这一份分发，移除两处重复的 9 分支 if/elif（参数语义由逐像素一致性测试锁定）。
- `gui.update_controls_state()` / `update_position_combo_state()` 改为数据驱动
  （`SLICE_CONTROL_SPEC` / `POSITION_KIND_KEYS`），按内部切片类型而非翻译文本判断，行为不变。
- `cli.py` 临时文件改用 `tempfile.mkstemp()` 生成进程内唯一名 + `os.replace()`，
  同进程多线程同时处理同名输出不再共用同一 `.name.pid.tmp`。
- 语言包：新增 2 条校验提示、更新预览文案 key（中英同步）；清理 38 条旧 CLI 时代已无任何引用的
  死 key（每包 162 → 126 条）。`tests/test_i18n.py` 的 `tr()` 正则覆盖单双引号，并新增
  「语言包无冗余 key」门禁。
- 测试 185 → **216 项**（GUI 12 → 15 项）：保留设备名带扩展名、缺失文件时间回退、枚举校验、
  `TimesliceError.detail`、`create_slice` 逐像素对照、预览抽样、越界设置回夹、同目录总数与仅成品提示等。
- 真机冒烟（云电脑 Xvnc :99，xcb 平台）32 → **36 项**全通过：新增 40 张素材抽样预览、
  仅成品目录专用提示、错误日志不含 traceback 等检查；截图新增 `06-preview-sampled.png`。
- README / SECURITY.md 同步更新。

## v5.7 — 2026-12-25

### 修复
- **极端长宽比素材在「缩放居中补边」下崩溃**：5000×1 这类细长图缩进 100×100 时短边取整为 0，
  `Image.resize` 报 `height and width must be > 0`，整次出图以「适配图片失败」中止。
  现在缩放后的宽高都保底 1 像素（长边不超过目标）；`crop_center` 同时保证放大后不小于目标尺寸，
  裁切框不会因浮点取整越界而补黑边。
- **输出文件名可被注入路径**（CWE-22）：`generate_output_filename()` 对未知 `slice_type`
  会原样拼进文件名（`slice_type="../../evil"` → `base-../../evil.jpg`），外部传入的
  `timestamp_str`、`extension` 也未清洗/校验。现在 `slice_type` 走已知类型白名单、扩展名走
  白名单归一化、时间戳与类型简称统一经过 `sanitize_filename()`，输出的始终是纯文件名。
- **未知切片类型先建输出目录再报错**：`run_timeslice()` 在触碰文件系统之前校验切片类型，
  非法类型直接抛 `ValueError`，不再留下空输出目录。
- **输入路径是文件时误报「输入目录中没有找到图片」**：`run_timeslice()` / `iter_images()` /
  `load_images()` / GUI 工作线程统一改用 `utils.ensure_input_dir()`，目录不存在与「不是目录」
  分别给出明确的中英文提示。
- **预览线程里创建 QPixmap**：Qt 只允许在 GUI 线程创建 `QPixmap`，`PreviewWorker` 之前在子线程
  调 `toqpixmap()`（在 xcb / offscreen 上碰巧能跑，其它平台可能告警或崩溃）。现在子线程只回传
  Pillow 图像，主线程 `_on_preview_ready()` 再转 `QPixmap`。
- GUI 文件名预览的扩展名映射不再写三段等价分支，统一复用 `EXTENSION_MAP`。

### 新增
- 圆形类切片（`circular_sector` / `circular_band`）遇到长宽比 ≥ 1.5 的素材时，预览状态栏提示
  「以图片短边为直径，长图两侧会留黑；想铺满整张画布请改用椭圆形类切片」（中英双语）。
- 实时预览参数集中到 `gui.py` 顶部常量：`PREVIEW_MAX_IMAGES`（8）、`PREVIEW_MAX_SIDE`（320），
  状态栏文案按常量格式化，不再写死数字；圆形留黑提示阈值 `CIRCULAR_ASPECT_HINT_RATIO` 同处定义。

### 工程
- 圆 / 椭圆 / 矩形三种环带的环半径分布（sqrt 展开、最内圈下限）原先各自复制一份，现统一为
  `slices._common.ring_extent()` / `inner_ring_extent()`；60 组尺寸×张数对比与原实现逐像素一致。
- 清理死代码：`utils.get_base_path()`（与 `i18n.get_base_path()` 语义冲突且无人调用）、
  `utils.is_frozen`、`utils.IMAGE_EXTENSIONS`。
- 测试 143 → **185 项**（GUI 9 → 12 项）：极端长宽比适配（scale / crop）、环带半径分布与极端素材、
  文件名注入 / 白名单 / 输出目录约束、未知类型不建目录、文件误报、预览线程回传 Pillow 图像、
  圆形留黑提示显示与消失、GUI 输入为文件报「不是目录」等回归用例。
- 真机冒烟（云电脑 Xvnc :99，xcb 平台）扩到 **32 项**全通过：新增预览常量文案、圆形留黑提示、
  取消后无半成品残留、单张文件误报等；取消用例素材加大到 30 张 2400×1800，消除与取消的竞态。
- README：修正 GUI 测试数量（此前写 8 项，实际 9 项 → 现 12 项），补充预览参数常量与圆形留黑提示说明。
- CI：`audit` 任务临时豁免 Pillow 的 CVE-2026-137940（2026-12-22 披露；`ImageMath` 整数除 / 模在 `INT32_MIN / -1` 时硬件异常，上游截至 2026-12-25 无修复版本、最新 13.0.0 仍在影响范围，本项目不使用 `ImageMath`）。豁免原因与复核条件记入 SECURITY.md「依赖豁免记录」，Pillow 发布修复版本后移除。

## v5.6 — 2026-12-20

### 修复
- **1080p 屏幕窗口超出屏幕**：表单内容约 1150px 高，此前直接把表单当 centralWidget，
  Qt 会把窗口撑到 1093px 高（含窗口边框 1125px），底部按钮贴边甚至被裁。
  现在表单放进 `QScrollArea`，「生成时间切片 / 取消处理」按钮固定在滚动区外的窗口底部
  始终可见；默认窗口高度按屏幕可用高度自适应（1080p 下 860×980），含边框完整落在屏幕内。

### 工程
- CI 新增 `gui-test` 任务：在 ubuntu-22.04 上安装 PyQt6 与 Qt offscreen 运行库，
  跑全部 GUI 冒烟用例；`test` 矩阵（3.9 / 3.12）保持不装 PyQt6（GUI 用例自动跳过）。
- 新增 `SECURITY.md`：漏洞报告方式（GitHub 私密漏洞报告，仓库已开启）、在范围内 / 外的
  安全问题定义、已有安全设计清单与披露流程。
- 测试 143 项（其中 GUI 9 项）：新增「可滚动表单 + 底部按钮固定」「默认窗口不超出屏幕」
  「切换语言后预览自动补刷」回归用例。
- 真机冒烟（云电脑 Xvnc :99，xcb 平台）扩展到 27 项，全部通过。

### 更正与说明
- R5 真机冒烟记录中的「切换语言后预览缩略图清空」是测量误差：截图时 300ms 防抖尚未触发。
  实测防抖结束（约 0.35s）预览会自动补刷，已补测试锁定该行为。
- 文档补充：圆形扇形 / 圆形环带以图片短边为直径，长宽比大时两侧留黑属预期行为；
  要铺满整张画布请用椭圆类切片。

## v5.5 — 2026-12-15

### 性能
- S 型「同一位置」模式改为**按条带包围盒**绘制并粘贴：原来每张图都分配整幅 H×W 的
  重采样数组与 mask（4K 素材约 36MB + 12MB/张），现在只分配该条带的包围盒高度（≈ H/n）。
  实测 10 张 4000×3000：水平 S 型 1.53s → 0.85s、垂直 S 型 1.15s → 0.56s，峰值内存 717MB → 574MB。
  逐列算法未变，80 组随机尺寸对比与旧实现逐像素一致。
- 同一分支不再多余地绘制一次整幅多边形 mask（该分支只用逐列精确 mask，画了也没人用）。

### 修复
- 输出目录=输入目录、且目录里只剩本工具生成的成品时，报错为「输入目录中没有找到图片」——
  文件明明在目录里，用户会以为是程序看错了。现在明确提示「输入目录中只有本工具生成的成品，
  请更换素材目录或指定其它输出目录」。
- `fit_image()` 的异常信息此前写死中文（`非法图片尺寸` / `图片尺寸…不一致` / `未知适配策略`），
  英文界面下用户会看到中文报错；现跟随 `lang` 翻译，并补进中英文语言包。
- GUI 预览线程的错误提示 `no images` / `slice returned None` / `未知切片类型` 混用英文与中文，
  现统一走翻译器。
- S 型「同一位置」模式的位置解析未复用 v5.4 的容错逻辑，`position="nan"` / `"inf"` 会落到条带末端
  而不是居中；现与条带类切片统一用 `parse_position_fraction`（合法取值输出逐像素不变）。

### 新增
- 窗口位置与大小持久化：关闭时保存，下次启动恢复；记录损坏时回退默认尺寸。

### 工程
- 测试 118 → **140 项**：S 型包围盒铺满校验（不同尺寸/张数）、非法位置回退（S 型）、
  仅剩成品时的报错文案、`fit_image` 报错语言、窗口几何保存/恢复与损坏回退。

## v5.4 — 2026-12-05

### 修复
- 输出目录与输入目录相同时，上一次生成的成品会被当成素材再次参与切片（第二次出图混入上一版成品的条带）。
  现在成品写入 EXIF `Software=PhotoTimeSlice` 标记，同目录输出时自动排除带标记的文件；
  GUI 的实时预览与时间戳计算同步生效。
- 位置参数 `position` 传入 `None`、空串、`"nan"` / `"inf"` 等非法值时，垂直 / 水平条带切片
  因只捕 `ValueError` 而抛 `TypeError`（`inf` 则是 `OverflowError`）中断出图；
  现统一由 `slices._common.parse_position_fraction` 解析，非法值回退居中，数值越界夹到 0~1。
- 图片很小而张数很多（如 9×7 配 40 张）时，S 型「同一位置」模式条带取整为 0 像素，
  `crop` 出空数组导致 `IndexError` 崩溃；条带现保证至少 1 像素。
- `Translator.load_translations()` 未归一化语言代码（v5.3 只归一化了 `get_translator`），
  GUI 直接用设置值调用时仍可能读到 `languages/` 之外的 `*.locpak`；入口处补上归一化。

### 工程
- 测试 95 → **118 项**：非法位置参数（含 `nan` / `inf` / 非数字对象）、条带退化为 0 像素、
  同目录重复出图结果一致性、成品标记与 `skip_generated`、语言代码入口归一化。
- 尝试把 S 型逐列重采样向量化（按行分块、按区域包围盒两种写法），实测反而更慢
  （10×4000×3000：1.5s → 1.9s，随机行 gather 的缓存命中率太低），已回退代码，
  本轮只保留退化条带修复。

## v5.3 — 2026-11-29

### 加固
- 像素上限改为**解码前**自行拦截：Pillow 只在超过 2 倍 `Image.MAX_IMAGE_PIXELS` 时抛异常，
  1~2 倍之间仅发 Warning（默认被忽略），图像仍会被整幅解码进内存。现在按 `w * h`
  预检并直接拒绝，报错带文件名与实际上限，避免恶意/异常大图把内存吃满。
- 语言代码白名单化（`i18n.normalize_lang`）：`lang` 会拼进 `languages/<lang>.locpak` 路径，
  形如 `"../../x"` 的取值可把路径逃出语言包目录（任意 `*.locpak` 读取，CWE-22）；
  现只接受 `en` / `zh_CN` 这类合法代码，非法值回退英文，且缓存键也按归一化结果。
- 基础文件名增加长度上限（80 字符 / 150 字节，按 UTF-8 字节与完整字符边界截断）。
  此前输入超长基础名会因拼上时间戳/类型后超出文件系统上限而抛 `[Errno 36] File name too long`。

### 性能
- 椭圆扇形切片补齐 mask 复用（此前仍在每张图上新建全尺寸 mask，是 v5.1 mask 复用的遗漏）：
  8 张 2400×1800 素材 0.137s → 0.126s，峰值内存 178.7MB → 174.6MB。

### 工程
- CI 移除已删除分支 `beta-developing` 的触发条件，只保留 `main`。
- 测试 84 → **95 项**：新增像素上限（1~2 倍警告区间）、超长基础名端到端保存、
  文件名按字节截断、语言代码归一化（含路径穿越取值回退）等用例。
- README 同步用例数量与输入防护说明。

## v5.2 — 2026-11-24

### 修复
- 读取照片时按 EXIF `Orientation` 摆正方向。手机竖拍照片通常是“横向像素 + 方向标记”，
  此前会被原样切进画面导致整张切片里的人物/景物横躺；现在仅在方向标记非 1 时才做转换，
  不给正常照片增加多余内存拷贝。

### 工程
- 新增 EXIF 方向用例，测试 82 → **84 项**。

## v5.1 — 2026-11-24

### 性能
- 环带 / 扇形五类切片改用「mask 复用 + paste 直贴」，不再逐图 `Image.composite`：
  4 张 4000×3000 素材下耗时 0.29–0.45s → 0.20–0.25s，内存峰值 365MB → 262MB（约 −28%）。

### 健壮性
- 超大图 / 解压炸弹（超出 `Image.MAX_IMAGE_PIXELS`）现在返回明确的中英文提示，
  不再抛出 Pillow 内部异常；损坏文件、非图片文件同样给出带文件名的清晰报错。

### 工程
- 测试从 66 项扩到 **82 项**：新增 i18n 语言包对齐检查、健壮性用例、GUI 无头冒烟测试
  （未安装 PyQt6 时自动跳过）。
- CI 新增 `pip-audit` 依赖漏洞扫描任务，requirements 命中已知 CVE 会直接失败。
- README 测试章节同步更新。

## v5.0 — 2026-11-21

### 修复
- 修复大写图片后缀（`.JPG` / `.PNG` 等）在大小写敏感文件系统（Linux / macOS）下完全无法被识别的问题；目录扫描改为单次遍历 + 后缀小写匹配，同时减少 13 次 glob 调用。
- 修复生成器（流式）输入且未提供 `num_images` 时第一张图片被重复计入、导致切片错位的问题（`slices/_common.iter_with_count`）。
- 修复英文界面下任务日志仍显示中文（`找到 N 张图片，开始处理...`）的双语遗漏。
- 修复输出扩展名未做校验的问题：形如 `extension="png/../../x"` 的取值会把文件写到输出目录之外（CWE-22），现限制为 `jpg / jpeg / png / webp`，并统一规范化（`.PNG` → `png`）。

### 性能
- 语言包按语言缓存（`i18n.get_translator`），不再为每张图片重复解析 JSON：150 张图端到端耗时 0.23s → 0.04s（约 5 倍）。

### 新增
- 原子写文件：先写同目录临时文件再 `os.replace`，进程中断不再留下半个文件。
- 界面设置持久化：输入/输出目录、基础名、切片类型、位置、排序、格式、尺寸适配、时间戳与各开关在关闭时保存、下次启动恢复（此前只保存主题与语言）。
- 跨平台打开成品图片：Windows `startfile` / macOS `open` / Linux `xdg-open`。

### 加固与工程
- `sys.path` 由插到首位改为追加，避免脚本目录内同名文件遮蔽标准库模块；移除未使用的 `LogEvent` 死代码。
- 新增 `requirements.txt`（Pillow / numpy / PyQt6，rawpy 作为可选），移除 README 中从未使用的 `tqdm` 依赖。
- 新增 `tests/` pytest 测试 66 项（目录发现、文件名清洗、9 种切片、覆盖无黑缝、扩展名白名单、防覆盖、进度回调等）。
- 新增 GitHub Actions CI（Python 3.9 / 3.12）：字节编译 + 全量测试。
