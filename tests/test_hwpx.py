"""HWPX end-to-end tests (fixtures in conftest.py)."""

import pytest

import syhwp


def test_detect_hwpx(sample_hwpx):
    assert syhwp.detect_format(sample_hwpx) == "hwpx"


def test_markdown_has_table(sample_hwpx):
    md = syhwp.extract_markdown(sample_hwpx)
    assert "| 구분 | 내용 |" in md
    assert "| --- | --- |" in md
    assert "사업기간" in md and "2026. 6. ~ 12." in md
    assert "표 뒤 마무리 문단." in md


def test_text_has_content_no_pipes(sample_hwpx):
    text = syhwp.extract_text(sample_hwpx)
    assert "구분" in text and "사업기간" in text
    assert "|" not in text  # text mode does not render pipe tables


def test_unsupported_format(tmp_path):
    p = tmp_path / "x.txt"
    p.write_bytes(b"hello, not a document")
    with pytest.raises(syhwp.UnsupportedFormatError):
        syhwp.detect_format(str(p))


def _package(tmp_path, section: str) -> str:
    """A one-section HWPX package built in memory (the conftest fixture's shape)."""
    import zipfile

    path = tmp_path / "built.hwpx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("version.xml", "<hv/>")
        z.writestr("Contents/section0.xml", section)
    return str(path)


_NS = (
    'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
)


def test_table_caption_is_read(tmp_path):
    """OWPML hangs the caption off the table, outside its rows."""
    section = (
        f"<hs:sec {_NS}><hp:p><hp:run><hp:tbl>"
        "<hp:caption><hp:subList><hp:p><hp:run>"
        "<hp:t>【최근 10년간 발표 현황】</hp:t>"
        "</hp:run></hp:p></hp:subList></hp:caption>"
        "<hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>분야</hp:t>"
        "</hp:run></hp:p></hp:subList></hp:tc></hp:tr>"
        "</hp:tbl></hp:run></hp:p></hs:sec>"
    )

    doc = syhwp.open(_package(tmp_path, section))

    assert [type(b).__name__ for b in doc.blocks] == ["Paragraph", "Table"]
    assert doc.blocks[0].text == "【최근 10년간 발표 현황】"
    # The caption is not a cell — the grid keeps only what the rows hold.
    assert [c.text for c in doc.blocks[1].cells] == ["분야"]


def test_caption_text_does_not_leak_into_cells(tmp_path):
    """A caption sitting inside ``hp:tbl`` must not be swept up as cell text."""
    section = (
        f"<hs:sec {_NS}><hp:p><hp:run><hp:tbl>"
        "<hp:caption><hp:subList><hp:p><hp:run><hp:t>캡션</hp:t>"
        "</hp:run></hp:p></hp:subList></hp:caption>"
        "<hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>값</hp:t>"
        "</hp:run></hp:p></hp:subList></hp:tc></hp:tr>"
        "</hp:tbl></hp:run></hp:p></hs:sec>"
    )

    table = syhwp.open(_package(tmp_path, section)).tables[0]

    assert "캡션" not in table.to_markdown()


def _tc(text: str, row: int, col: int, row_span: int = 1, col_span: int = 1) -> str:
    return (
        "<hp:tc><hp:subList><hp:p><hp:run>"
        f"<hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>"
        f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/>'
        f'<hp:cellSpan colSpan="{col_span}" rowSpan="{row_span}"/></hp:tc>'
    )


def test_cells_keep_their_columns_under_a_vertical_merge(tmp_path):
    """A merged cell is written once, so the row below it has fewer ``tc``s:
    each cell's column comes from its ``cellAddr``, not its index in the row."""
    section = (
        f"<hs:sec {_NS}><hp:p><hp:run>"
        '<hp:tbl rowCnt="3" colCnt="3">'
        "<hp:tr>" + _tc("분야", 0, 0) + _tc("사업명", 0, 1) + _tc("예산", 0, 2) + "</hp:tr>"
        "<hp:tr>" + _tc("디지털", 1, 0, row_span=2) + _tc("AI 바우처", 1, 1) + _tc("306", 1, 2) + "</hp:tr>"
        "<hp:tr>" + _tc("클라우드 전환", 2, 1) + _tc("9", 2, 2) + "</hp:tr>"
        "</hp:tbl></hp:run></hp:p></hs:sec>"
    )
    doc = syhwp.open(_package(tmp_path, section))
    table = next(b for b in doc.blocks if isinstance(b, syhwp.Table))
    assert table.grid() == [
        ["분야", "사업명", "예산"],
        ["디지털", "AI 바우처", "306"],
        ["", "클라우드 전환", "9"],
    ]
    cell = next(c for c in table.cells if c.text == "디지털")
    assert (cell.row_span, cell.col_span) == (2, 1)


def test_cells_without_an_address_fall_back_to_their_index(tmp_path):
    section = (
        f"<hs:sec {_NS}><hp:p><hp:run><hp:tbl>"
        "<hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>a</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
        "<hp:tc><hp:subList><hp:p><hp:run><hp:t>b</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr>"
        "</hp:tbl></hp:run></hp:p></hs:sec>"
    )
    doc = syhwp.open(_package(tmp_path, section))
    table = next(b for b in doc.blocks if isinstance(b, syhwp.Table))
    assert table.grid() == [["a", "b"]]
