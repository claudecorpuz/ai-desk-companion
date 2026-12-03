import pytest

from companion.config import load_config
from companion.face.expression import MOODS, Expression, blend
from companion.face.render import FaceRenderer


def test_every_configured_mood_has_a_face():
    # The brain may pick any mood in config.yaml; each needs an expression
    assert set(load_config().persona.moods) <= set(MOODS)


def test_blend_ends_are_the_inputs():
    a, b = MOODS["neutral"], MOODS["love"]
    assert blend(a, b, 0) == a
    assert blend(a, b, 1) == b


def test_blend_halfway_averages_numbers_and_switches_symbols_at_half():
    a = Expression(eye_open=1.0, extra="")
    b = Expression(eye_open=0.0, extra="zzz")
    half = blend(a, b, 0.5)
    assert half.eye_open == pytest.approx(0.5)
    assert half.extra == "zzz"
    assert blend(a, b, 0.49).extra == ""


def test_blend_clamps_t():
    a, b = Expression(eye_open=1.0), Expression(eye_open=0.0)
    assert blend(a, b, 2.0) == b and blend(a, b, -1.0) == a


def test_expressions_are_frozen():
    with pytest.raises(AttributeError):
        MOODS["happy"].blush = 1.0  # a shared mood must never be changed by accident


@pytest.mark.parametrize("name", list(MOODS))
def test_each_mood_renders_at_screen_size(name):
    image = FaceRenderer(240, 240).render(MOODS[name])
    assert image.size == (240, 240)
    assert image.getbbox() is not None  # something was drawn


def test_renderer_fits_other_screen_sizes():
    image = FaceRenderer(320, 170).render(MOODS["happy"])  # a wide rectangular screen
    assert image.size == (320, 170)


def test_closed_eyes_differ_from_open_eyes():
    renderer = FaceRenderer(240, 240)
    assert renderer.render(Expression(eye_open=1)).tobytes() != \
        renderer.render(Expression(eye_open=0)).tobytes()
