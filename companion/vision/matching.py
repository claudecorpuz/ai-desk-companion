"""YOUR EXERCISE (Phase 5 step 3): is this face someone July knows?

SFace turns a face into an "embedding": 128 numbers (a numpy array of shape (128,)). Think of
it as an arrow pointing somewhere in a 128-dimensional space. Photos of the same person give
arrows pointing in nearly the same direction; different people point elsewhere. How long the
arrow is doesn't matter, only its direction.

Cosine similarity measures exactly that: the cosine of the angle between two arrows.
    same direction  ->  1.0
    at right angles ->  0.0
    opposite        -> -1.0

    cosine_similarity(a, b) = dot(a, b) / (length(a) * length(b))
    dot(a, b)  = a[0]*b[0] + a[1]*b[1] + ... + a[127]*b[127]
    length(a)  = sqrt(dot(a, a))

In C# you'd write a for-loop summing a[i] * b[i]. With numpy the whole array works at once:
    np.dot(a, b)         the dot product (also written a @ b)
    np.linalg.norm(a)    the length

Run the tests with:  python -m pytest tests/test_vision.py -k match
"""
import numpy as np

# OpenCV's own suggested line for SFace with cosine similarity: at or above = same person.
# (Measured in this project: same person ~0.9, different people ~0.1.)
DEFAULT_THRESHOLD = 0.363


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """How alike two embeddings are, -1..1. Return a plain Python float (wrap with float()).

    Careful: if either arrow has length 0 (all zeros), dividing would fail. Return 0.0 then.
    """
    raise NotImplementedError("Your turn: see the explanation at the top of this file")


def best_match(embedding: np.ndarray, known: dict[str, np.ndarray],
               threshold: float = DEFAULT_THRESHOLD) -> tuple[str | None, float]:
    """Who is this? Compare the embedding with every known person and return
    (name, similarity) for the most similar one.

    If nobody reaches the threshold, return (None, best_similarity_seen): a stranger, but say
    how close the nearest was (useful for tuning the threshold).
    If `known` is empty, return (None, 0.0).

    Example: known = {"claude": array([...]), "maria": array([...])}
    Hint: loop over known.items() like a C# foreach over a Dictionary, keep the best so far.
    """
    raise NotImplementedError("Your turn: see the explanation at the top of this file")
