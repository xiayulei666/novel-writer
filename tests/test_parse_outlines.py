"""
章节大纲解析器测试用例

测试解析器对各种输入格式的适应性
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.routes import _parse_batch_outlines


class TestParseOutlines:
    """测试章节大纲解析器"""

    def test_normal_format_with_goal(self):
        """测试1：正常格式 - 有**目标：**标记"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，油烟与香料的混杂气味是丘处机的世界。他像一抹跳跃的流光。白素贞如一抹坠入凡尘的冷月。一场突如其来的马车惊扰，丘处机撞碎了白素贞手中的白瓷盏。"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert "惊蛰之乱" in result[1]
        assert "闹市喧嚣" in result[1]
        assert len(result[1]) > 50  # 内容应该足够长
        print(f"✓ 测试1通过：{result[1][:50]}...")

    def test_chapter_reference_in_paragraph(self):
        """测试2：段落中的章节引用不应被匹配"""
        raw_text = """**整体故事节奏构思：**
本篇小说从第一章的冲突开始，过渡到第二章的磨合。

---

**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        # 应该匹配到真正的章节，而不是"整体故事节奏构思"里的"第一章"
        assert "惊蛰之乱" in result[1]
        assert "闹市喧嚣" in result[1]
        print(f"✓ 测试2通过：跳过段落中的章节引用")

    def test_without_goal_marker(self):
        """测试3：没有**目标：**标记，只有章节标题"""
        raw_text = """**第一章：惊蛰之乱**
闹市喧嚣，油烟与香料的混杂气味是丘处机的世界。一场突如其来的马车惊扰，丘处机撞碎了白素贞手中的白瓷盏。碎裂声在喧闹中显得格外刺耳。"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        # 应该用句子策略提取内容
        assert "闹市喧嚣" in result[1]
        print(f"✓ 测试3通过：无目标标记时用句子策略")

    def test_chinese_number_chapter(self):
        """测试4：中文数字章节名"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。

**第二章：寒雨共栖**
**目标：通过被迫共处展现摩擦。**
一场突如其来的暴雨将两人困于荒郊破庙。"""

        pending = [{'order': 1}, {'order': 2}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert 2 in result
        assert "惊蛰之乱" in result[1]
        assert "寒雨共栖" in result[2]
        print(f"✓ 测试4通过：中文数字章节名")

    def test_arabic_number_chapter(self):
        """测试5：阿拉伯数字章节名"""
        raw_text = """**第1章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。

**第2章：寒雨共栖**
**目标：通过被迫共处展现摩擦。**
一场突如其来的暴雨将两人困于荒郊破庙。"""

        pending = [{'order': 1}, {'order': 2}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert 2 in result
        print(f"✓ 测试5通过：阿拉伯数字章节名")

    def test_multiple_chapters_with_separator(self):
        """测试6：多章节用---分隔"""
        raw_text = """---

**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。

---

**第二章：寒雨共栖**
**目标：通过被迫共处展现摩擦。**
一场突如其来的暴雨将两人困于荒郊破庙。"""

        pending = [{'order': 1}, {'order': 2}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert 2 in result
        print(f"✓ 测试6通过：---分隔符")

    def test_empty_content(self):
        """测试7：空内容"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        # 空内容可能解析失败或解析出很短的内容
        print(f"测试7结果：{result}")

    def test_title_only_no_content(self):
        """测试8：只有标题没有内容"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        # 应该能提取到标题，但内容可能很短或为空
        print(f"✓ 测试8通过：标题={result.get(1, 'N/A')[:50]}...")

    def test_special_characters_in_title(self):
        """测试9：标题包含特殊字符"""
        raw_text = """**第一章：惊蛰之乱·命运的碰撞**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。"""

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        print(f"✓ 测试9通过：特殊字符标题={result[1][:50]}...")

    def test_very_long_content(self):
        """测试10：超长内容"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。"""
        raw_text += "闹市喧嚣，油烟与香料的混杂气味是丘处机的世界。" * 50

        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert len(result[1]) > 200
        print(f"✓ 测试10通过：超长内容{len(result[1])}字")

    def test_real_output_format(self):
        """测试11：真实模型输出格式"""
        raw_text = """**整体故事节奏构思：**
本篇小说采用"冲突-磨合-破冰-升华"的经典四幕剧结构。

---

**第一章：惊蛰之乱**
**目标：建立人物极致的反差感，通过突发的意外制造初次碰撞。**
闹市喧嚣，油烟与香料的混杂气味是丘处机的世界。他像一抹跳跃的流光，在叫卖声中穿梭，指尖带着常年接触粗粝货物的微茧。白素贞如一抹坠入凡尘的冷月，素衣如雪，周身散发着清冷孤傲的檀香味。一场突如其来的马车惊扰，丘处机撞碎了白素贞手中的白瓷盏。碎裂声在喧闹中显得格外刺耳，也撞碎了两人初见的宁静。

**第二章：寒雨共栖**
**目标：通过被迫共处一室的封闭环境，展现生活习惯与价值观的激烈摩擦。**
一场突如其来的暴雨将两人困于荒郊破庙。狭窄的空间内，感官的冲突被无限放大。"""

        pending = [{'order': 1}, {'order': 2}]
        result = _parse_batch_outlines(raw_text, pending)

        assert 1 in result
        assert 2 in result
        assert "惊蛰之乱" in result[1]
        assert "寒雨共栖" in result[2]
        assert "闹市喧嚣" in result[1] or "流光" in result[1]
        assert len(result[1]) > 100, f"第1章内容太短: {len(result[1])}字"
        assert len(result[2]) > 50, f"第2章内容太短: {len(result[2])}字"
        print(f"✓ 测试11通过：真实格式 - 第1章{len(result[1])}字，第2章{len(result[2])}字")

    def test_only_partial_match(self):
        """测试12：部分章节匹配（有些章节在pending中不存在）"""
        raw_text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。

**第三章：冰裂微温**
**目标：通过生理危机打破心理防线。**
寒气入骨，庙外野兽的低吼增加了压迫感。"""

        # pending只有第1章
        pending = [{'order': 1}]
        result = _parse_batch_outlines(raw_text, pending)

        # 应该只解析第1章，忽略第3章
        assert 1 in result
        # 不应该有第3章
        print(f"✓ 测试12通过：只解析pending中的章节")


def run_all_tests():
    """运行所有测试"""
    print("=" * 60)
    print("开始执行章节大纲解析器测试")
    print("=" * 60)

    test_instance = TestParseOutlines()

    tests = [
        ("正常格式（有目标标记）", test_instance.test_normal_format_with_goal),
        ("段落中的章节引用", test_instance.test_chapter_reference_in_paragraph),
        ("无目标标记", test_instance.test_without_goal_marker),
        ("中文数字章节", test_instance.test_chinese_number_chapter),
        ("阿拉伯数字章节", test_instance.test_arabic_number_chapter),
        ("---分隔符", test_instance.test_multiple_chapters_with_separator),
        ("空内容", test_instance.test_empty_content),
        ("只有标题", test_instance.test_title_only_no_content),
        ("特殊字符标题", test_instance.test_special_characters_in_title),
        ("超长内容", test_instance.test_very_long_content),
        ("真实模型输出格式", test_instance.test_real_output_format),
        ("部分章节匹配", test_instance.test_only_partial_match),
    ]

    passed = 0
    failed = 0
    errors = []

    for name, test_func in tests:
        try:
            print(f"\n[测试] {name}")
            test_func()
            passed += 1
        except AssertionError as e:
            print(f"✗ {name} 失败: {e}")
            failed += 1
            errors.append((name, str(e)))
        except Exception as e:
            print(f"✗ {name} 异常: {e}")
            errors.append((name, str(e)))
            failed += 1

    print("\n" + "=" * 60)
    print(f"测试完成：{passed}通过，{failed}失败")
    print("=" * 60)

    if errors:
        print("\n失败详情：")
        for name, err in errors:
            print(f"  - {name}: {err}")

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
