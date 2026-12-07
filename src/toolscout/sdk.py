"""The decorator. It only labels a function and never changes how it behaves."""


def tool(function=None, *, writes: bool = False):
    def mark(target):
        target.__toolscout__ = {"writes": writes}
        return target

    return mark if function is None else mark(function)
