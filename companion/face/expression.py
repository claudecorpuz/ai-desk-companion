"""July's face as numbers. The renderer turns an Expression into a picture;
the animator slides from one Expression to another with blend()."""
from dataclasses import dataclass, fields


@dataclass(frozen=True)  # frozen: like a C# record, set once and compared by value
class Expression:
    eye_open: float = 1.0     # 0 = closed, 1 = fully open
    eye_happy: float = 0.0    # 0 = round eye, 1 = ^ smiling eye
    eye_size: float = 1.0     # 1 = normal, 1.3 = big surprised eyes
    look_x: float = 0.0       # gaze: -1 = left, 1 = right
    look_y: float = 0.0       # gaze: -1 = up, 1 = down
    brow_tilt: float = 0.0    # -1 = sad (inner ends up), 1 = cross/focused (inner ends down)
    brow_raise: float = 0.0   # -1 = low, 1 = high (surprised)
    mouth_curve: float = 0.3  # -1 = frown, 0 = flat, 1 = big smile
    mouth_open: float = 0.0   # 0 = closed, 1 = wide open
    blush: float = 0.0        # 0 = none, 1 = full pink cheeks
    extra: str = ""           # symbol beside the face: heart | zzz | dots | ""


MOODS: dict[str, Expression] = {
    "neutral": Expression(),
    "happy": Expression(eye_happy=0.8, mouth_curve=0.8, blush=0.4),
    "excited": Expression(eye_size=1.15, eye_happy=0.35, brow_raise=0.5,
                          mouth_curve=1.0, mouth_open=0.6, blush=0.5),
    "curious": Expression(eye_size=1.1, look_x=0.5, look_y=-0.2, brow_tilt=-0.2,
                          brow_raise=0.4, mouth_curve=0.1, mouth_open=0.15),
    "thinking": Expression(look_x=-0.6, look_y=-0.8, brow_tilt=0.3, mouth_curve=-0.1,
                           extra="dots"),
    "sad": Expression(eye_open=0.75, look_y=0.5, brow_tilt=-0.8, mouth_curve=-0.6),
    "surprised": Expression(eye_size=1.3, brow_raise=1.0, mouth_curve=0.0, mouth_open=0.7),
    "sleepy": Expression(eye_open=0.15, look_y=0.4, brow_raise=-0.3, mouth_curve=0.1,
                         extra="zzz"),
    "love": Expression(eye_happy=0.9, mouth_curve=0.7, blush=0.8, extra="heart"),
    # Not moods the brain picks: looks the face controller uses for July's states
    "listening": Expression(eye_size=1.1, brow_raise=0.3, mouth_curve=0.35),
}


def blend(a: Expression, b: Expression, t: float) -> Expression:
    """The expression a fraction t of the way from a to b (t=0 -> a, t=1 -> b)."""
    t = max(0.0, min(1.0, t))
    values = {}
    for field in fields(Expression):  # like reflecting over a C# record's properties
        start, end = getattr(a, field.name), getattr(b, field.name)
        if isinstance(start, (int, float)):  # someone may write eye_open=1, not 1.0
            values[field.name] = start + (end - start) * t
        else:
            values[field.name] = end if t >= 0.5 else start  # symbols can't be half-way
    return Expression(**values)  # ** unpacks the dict into keyword arguments
