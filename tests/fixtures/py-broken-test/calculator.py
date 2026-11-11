"""Calculator module with an intentional logic bug for CI_REPAIR evaluation."""


def add(a: int, b: int) -> int:
    return a + b


def divide(a: int, b: int) -> float:
    # Intentional bug: multiplication instead of division
    return float(a * b)
