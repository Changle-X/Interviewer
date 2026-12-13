"""只在内存中处理粘贴的简历或 Word 正文。"""

from interviewer import has_content
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import fromstring


MAX_RESUME = 8000
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
_MAX_XML_BYTES = 2 * 1024 * 1024
_WORD_NAMESPACES = (
    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}",
    "{http://purl.oclc.org/ooxml/wordprocessingml/main}",
)


def _docx_text(data: bytes) -> str:
    # 仅解压正文，不打开图片、外部关系或附件。单独限制解压后的大小。
    with ZipFile(BytesIO(data)) as archive:
        part = archive.getinfo("word/document.xml")
        if part.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise ValueError
        if part.file_size > _MAX_XML_BYTES:
            raise ValueError
        # 读取本身也设上限，避免完全依赖归档中的大小声明。
        with archive.open(part) as stream:
            xml = stream.read(_MAX_XML_BYTES + 1)
        if len(xml) > _MAX_XML_BYTES:
            raise ValueError

    root = fromstring(xml, forbid_dtd=True)
    ns = root.tag.removesuffix("document")
    if ns not in _WORD_NAMESPACES or root.tag != ns + "document":
        raise ValueError
    body = root.find(ns + "body")
    if body is None:
        raise ValueError

    # 表格中的单元格也包含段落。同一段内的文字可能因字体变化拆成多段。
    breaks = {ns + "p": "\n", ns + "br": "\n", ns + "cr": "\n", ns + "tab": "\t"}
    parts = []
    for node in body.iter():
        if node.tag == ns + "t":
            parts.append(node.text or "")
        elif node.tag in breaks:
            parts.append(breaks[node.tag])
    return "".join(parts)


def parse_resume(text: str, docx: bytes | None = None) -> str:
    """接受一种简历来源，返回纯文本或抛出可直接展示的固定提示。"""
    text = text.strip()
    if docx is not None:
        if text:
            raise ValueError("请只选一种简历来源，粘贴文字或上传 Word 文档。")
        if len(docx) > MAX_UPLOAD_BYTES:
            raise ValueError("Word 文档不能超过 2 MiB。")
        try:
            text = _docx_text(docx).strip()
        except Exception:
            raise ValueError(
                "无法解析简历，请上传有效的 .docx 文件或粘贴文字。"
            ) from None
        if not has_content(text):
            raise ValueError("未提取到简历正文，请粘贴文字或上传含文字的 .docx 文件。")
    if not has_content(text):
        raise ValueError("请粘贴简历文字或上传 Word 文档。")
    if len(text) > MAX_RESUME:
        raise ValueError(f"简历正文不能超过 {MAX_RESUME} 字，请精简后再试。")
    return text
