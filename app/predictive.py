from functools import lru_cache


SUGGESTIONS = 5


@lru_cache(maxsize=4)
def word_index(groups: tuple[tuple[str, str], ...]) -> tuple[dict, dict]:
    from wordfreq import top_n_list

    digits = {letter: digit for digit, letters in groups for letter in letters.lower()
              if digit in "23456789" and "a" <= letter <= "z"}
    exact: dict[str, list[str]] = {}
    prefixes: dict[str, list[str]] = {}
    for word in top_n_list("en", 35000, ascii_only=True):
        if not word or any(letter not in digits for letter in word):
            continue
        code = "".join(digits[letter] for letter in word)
        word = "I" if word == "i" else word
        bucket = exact.setdefault(code, [])
        if len(bucket) < SUGGESTIONS:
            bucket.append(word)
        for end in range(1, len(code)):
            bucket = prefixes.setdefault(code[:end], [])
            if len(bucket) < SUGGESTIONS:
                bucket.append(word)
    return exact, prefixes


class PredictiveInput:
    def __init__(self, layout: dict[str, str]):
        self.exact, self.prefixes = word_index(tuple(layout.items()))
        self.reset()

    def reset(self) -> None:
        self.digits = ""
        self.index = 0

    def add(self, digit: str) -> None:
        if len(self.digits) < 32:
            self.digits += digit
            self.index = 0

    def delete(self) -> None:
        self.digits = self.digits[:-1]
        self.index = 0

    def choices(self) -> list[str]:
        return (self.exact.get(self.digits, []) + self.prefixes.get(self.digits, []))[:SUGGESTIONS]

    def current(self) -> str:
        choices = self.choices()
        return choices[self.index] if choices else ""

    def next(self) -> None:
        choices = self.choices()
        if choices:
            self.index = (self.index + 1) % len(choices)
