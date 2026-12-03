"""Free skill test: scoring and level placement (never a 'selection')."""

QUESTIONS_PER_TEST = 10
TIME_LIMIT_MINUTES = 30
GRACE_SECONDS = 60  # network delay allowance on submit

LEVEL_LABELS = {"beginner": "Beginner", "intermediate": "Intermediate", "advanced": "Advanced"}


def level_for(percent: int) -> str:
    if percent >= 75:
        return "advanced"
    if percent >= 40:
        return "intermediate"
    return "beginner"


def score_answers(answers: list[int | None], correct: list[int]) -> int:
    return sum(1 for given, right in zip(answers, correct, strict=True) if given == right)


def percent_of(score: int, total: int) -> int:
    return round(score * 100 / total) if total else 0


def placement_message(level: str) -> str:
    return (
        f"Your level placement: {LEVEL_LABELS[level]}. This is not a selection test: "
        "every student can join, and we use your level to suggest where to start."
    )
