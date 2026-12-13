"""用内存里的虚构 Word 正文测试简历解析。"""

import unittest
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from resume_input import MAX_RESUME, MAX_UPLOAD_BYTES, parse_resume


def word_file(body: str, preamble: str = "") -> bytes:
    document = (
        preamble
        + '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + f"<w:body>{body}</w:body></w:document>"
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/header1.xml", "忽略此处的虚构页眉")
    return buffer.getvalue()


class ResumeInputTests(unittest.TestCase):
    def test_pasted_text_and_limit(self):
        self.assertEqual(parse_resume("  虚构项目\n文本分类　"), "虚构项目\n文本分类")
        self.assertEqual(parse_resume("甲" * MAX_RESUME), "甲" * MAX_RESUME)
        with self.assertRaisesRegex(ValueError, "8000"):
            parse_resume("甲" * (MAX_RESUME + 1))

    def test_requires_one_nonempty_source(self):
        with self.assertRaises(ValueError):
            parse_resume("\n \t　")
        with self.assertRaisesRegex(ValueError, "只选一种"):
            parse_resume("虚构简历", word_file("<w:p/>"))
        with self.assertRaisesRegex(ValueError, "未提取"):
            parse_resume("", word_file("<w:p><w:r><w:t>　</w:t></w:r></w:p>"))

    def test_paragraphs_runs_and_table_in_order(self):
        data = word_file(
            "<w:p><w:r><w:t>虚构</w:t></w:r><w:r><w:t>项目</w:t></w:r></w:p>"
            "<w:tbl><w:tr>"
            "<w:tc><w:p><w:r><w:t>任务</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>分类</w:t><w:br/><w:t>标注</w:t></w:r></w:p></w:tc>"
            "</w:tr></w:tbl>"
            "<w:p><w:r><w:t>技能</w:t><w:tab/><w:t>Python</w:t></w:r></w:p>"
        )
        self.assertEqual(
            parse_resume(" ", data), "虚构项目\n任务\n分类\n标注\n技能\tPython"
        )

    def test_separate_file_xml_and_text_limits(self):
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            parse_resume("", b"x" * (MAX_UPLOAD_BYTES + 1))
        oversized = word_file(" " * (MAX_UPLOAD_BYTES + 1))
        self.assertLess(len(oversized), MAX_UPLOAD_BYTES)
        with self.assertRaisesRegex(ValueError, "无法解析"):
            parse_resume("", oversized)
        long_text = "甲" * (MAX_RESUME + 1)
        with self.assertRaisesRegex(ValueError, "8000"):
            parse_resume("", word_file(f"<w:p><w:r><w:t>{long_text}</w:t></w:r></w:p>"))

    def test_corruption_and_doctype_have_safe_errors(self):
        for data in (
            b"",
            b"not a Word file",
            word_file("<w:p>"),
            word_file(
                "<w:p><w:r><w:t>&example;</w:t></w:r></w:p>",
                '<!DOCTYPE document [<!ENTITY example "虚构内容">]>',
            ),
        ):
            with self.assertRaises(ValueError) as caught:
                parse_resume("", data)
            self.assertEqual(
                str(caught.exception),
                "无法解析简历，请上传有效的 .docx 文件或粘贴文字。",
            )
