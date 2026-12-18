import pytest

from app.services.people import short_name


@pytest.mark.parametrize(
    ("full_name", "expected"),
    [
        ("Sara Bennani", "Sara B."),
        ("Ali Ben Moussa", "Ali M."),  # the initial of the last name, not the middle one
        ("  imane   el idrissi ", "imane I."),
        ("Youssef", "Youssef"),
        (None, None),
        ("", None),
    ],
)
def test_short_name_shows_first_name_and_an_initial(
    full_name: str | None, expected: str | None
) -> None:
    assert short_name(full_name) == expected
