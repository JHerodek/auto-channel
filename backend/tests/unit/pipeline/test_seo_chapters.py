from autochannel.pipeline.seo_chapters import build_chapters, format_timestamp


def test_example_from_the_plan() -> None:
    sections = [(0.0, "Introdução"), (45.2, "Rotina"), (150.0, "Erros"), (400.9, "Conclusão")]
    assert build_chapters(sections, total_s=500) == (
        "0:00 Introdução\n0:45 Rotina\n2:30 Erros\n6:40 Conclusão"
    )


def test_two_sections_is_not_enough() -> None:
    assert build_chapters([(0.0, "A"), (30.0, "B")], total_s=60) == ""


def test_six_second_section_is_too_short() -> None:
    sections = [(0.0, "A"), (6.0, "B"), (100.0, "C")]
    assert build_chapters(sections, total_s=200) == ""


def test_first_chapter_must_start_at_zero() -> None:
    sections = [(1.0, "A"), (40.0, "B"), (80.0, "C")]
    assert build_chapters(sections, total_s=120) == ""


def test_hours_format() -> None:
    assert format_timestamp(3725) == "1:02:05"
    assert format_timestamp(65) == "1:05"
