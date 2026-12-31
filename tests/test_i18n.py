"""i18n 一致性测试：语言包 key 对齐、代码里用到的 key 必须存在、无空翻译。"""
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    with open(os.path.join(ROOT, "languages", name), encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def packs():
    return load("zh_CN.locpak"), load("en.locpak")


def test_pack_key_parity(packs):
    zh, en = packs
    assert set(zh) == set(en), "中英文语言包 key 不一致"


def test_no_empty_translation(packs):
    for name, pack in zip(("zh_CN", "en"), packs):
        empty = [k for k, v in pack.items() if not str(v).strip()]
        assert not empty, f"{name} 存在空翻译: {empty[:5]}"


def test_all_tr_literals_have_keys(packs):
    """代码里 tr("...") / tr('...') 出现的字面量都要在语言包里有对应条目。"""
    zh, en = packs
    used = set()
    pattern = re.compile(
        r'''(?:self\.|translator\.)?tr\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')''')
    for fname in ("gui.py", "cli.py", "utils.py"):
        src = open(os.path.join(ROOT, fname), encoding="utf-8").read()
        for double_quoted, single_quoted in pattern.findall(src):
            literal = double_quoted or single_quoted
            used.add(literal.replace('\\"', '"').replace("\\'", "'"))
    missing = sorted(u for u in used if u not in zh or u not in en)
    assert not missing, f"缺少翻译键: {missing[:8]}"


def test_no_orphan_keys_in_language_packs(packs):
    """语言包里的每个 key 都要在应用代码里被引用（字面量或映射表），防止死条目累积。"""
    zh, _ = packs
    chunks = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "languages", "tests", "__pycache__")]
        for fname in filenames:
            if fname.endswith(".py"):
                with open(os.path.join(dirpath, fname), encoding="utf-8") as fh:
                    chunks.append(fh.read())
    blob = "\n".join(chunks).replace('\\"', '"')
    orphans = sorted(k for k in zh if k not in blob)
    assert not orphans, f"语言包存在未引用的冗余 key: {orphans[:8]}"


def test_translator_falls_back_to_key():
    from i18n import Translator
    t = Translator("zh_CN")
    assert t.tr("这个键一定不存在") == "这个键一定不存在"


def test_translator_cached_per_language():
    from i18n import get_translator
    a = get_translator("zh_CN")
    b = get_translator("zh_CN")
    assert a is b
    assert get_translator("en").tr("张图片") == "images"


@pytest.mark.parametrize("raw", [
    "../../etc/passwd", "..%2f", "", None, "zh/../../x", "en;rm -rf /",
])
def test_language_code_is_sanitized(raw):
    """语言代码会被拼进语言包路径，非法值必须回退英文而不是逃出 languages 目录。"""
    from i18n import DEFAULT_LANG, normalize_lang
    assert normalize_lang(raw) == DEFAULT_LANG


def test_language_code_accepts_valid_codes():
    from i18n import normalize_lang
    assert normalize_lang("zh_CN") == "zh_CN"
    assert normalize_lang("pt_BR") == "pt_BR"
    assert normalize_lang(" en ") == "en"


def test_load_translations_normalizes_language():
    """GUI 会直接用设置里的语言值调用 load_translations，入口必须归一化。"""
    from i18n import Translator
    t = Translator("zh_CN")
    t.load_translations("../../etc/passwd")
    assert t.lang == "en"
    assert t.tr("垂直切片") == "Vertical Slice"
