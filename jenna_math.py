# -*- coding: utf-8 -*-
"""Примеры и тригонометрия считаются кодом: маленькая модель в них ошибается."""
import math
import random
import re

import jenna_extra

LEAD = re.compile(r"^(?:(?:дженна|женя|а|ну|и|так|слушай|скажи|подскажи|сколько|насколько|будет|чему|равен|равно|равна|"
                  r"посчитай|вычисли|нет)\b[\s,]*)+")
FUNCS = (("косинус", r"ко[сщ][иея]\w*|косянус\w*", math.cos), ("синус", r"с[иы]нус\w*|сину", math.sin),
         ("тангенс", r"тангенс\w*", math.tan))
ANY_FUNC = "|".join(pattern for _, pattern, _ in FUNCS)
NUMBER = r"-?\d{1,12}(?:\.\d{1,8})?"
WORDS = ((r"умножить на|умножь на|помножить на|(?<=\d) х (?=\d)", " * "), (r"(?:раз|по)?делить на|раздели на", " / "),
         (r"\bплюс\b", " + "), (r"\bминус\b", " - "), (r"в степени", " ^ "), (r"в квадрате", " ^ 2 "))
TAILS = ("Мр, легко.", "Я умная кошка.", "Можешь погладить за это.", "Не благодари. Хотя нет, благодари.")


def show(value):
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return ("0" if text == "-0" else text).replace(".", ",")


def reply(value):
    return f"Это {show(value)}. {random.choice(TAILS)}"


def calculate(expression):
    """Считает «2 + 2 * 3» без eval: сначала степени, потом умножение, потом сложение."""
    tokens = re.findall(r"(?<![\d.])-\d+(?:\.\d+)?|\d+(?:\.\d+)?|[-+*/^]", expression.replace(" ", ""))
    values = [float(tokens[0])] + [float(t) for t in tokens[2::2]]
    signs = tokens[1::2]
    for group in ("^", "*/", "+-"):
        i = 0
        while i < len(signs):
            if signs[i] not in group:
                i += 1
                continue
            a, b, sign = values[i], values[i + 1], signs.pop(i)
            if sign == "^" and (abs(b) > 100 or abs(a) > 1e6):
                raise OverflowError
            values[i:i + 2] = [a ** b if sign == "^" else a * b if sign == "*" else a / b if sign == "/"
                               else a + b if sign == "+" else a - b]
    return values[0]


def answer(text):
    """Ответ на пример или None, если это не математика."""
    s = str(text).lower().replace("ё", "е").strip(" .!?")
    if len(s) > 80:
        return None
    asked = bool(re.search(r"\b(?:сколько|насколько|чему|посчитай|вычисли)\b", s))
    s = jenna_extra.digits(LEAD.sub("", s))
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    try:
        # «косинус, а нет, синус 45»: считается то, что названо последним
        s = re.sub(rf"^(?:{ANY_FUNC})[\s,]*а нет[\s,]*", "", s)
        for title, pattern, function in FUNCS:
            found = re.match(rf"(?:{pattern})\b[\s,]*(.*)$", s)
            if not found:
                continue
            number = re.fullmatch(rf"(?:(?:с|со|от|из)\s+)?({NUMBER})(?:\s*градус\w*)?", found.group(1))
            if not number:
                return f"Не расслышала число. {title.capitalize()} скольки градусов?" if asked else None
            degrees = float(number.group(1))
            if title == "тангенс" and degrees % 180 == 90:
                return "Такого тангенса не существует."
            return reply(function(math.radians(degrees)))
        root = re.fullmatch(rf"(?:квадратный )?корень (?:из )?({NUMBER})", s)
        if root:
            value = float(root.group(1))
            return reply(math.sqrt(value)) if value >= 0 else "Из отрицательного корень не извлеку."
        percent = re.fullmatch(rf"({NUMBER}) ?(?:%|процент\w*) от ({NUMBER})", s)
        if percent:
            return reply(float(percent.group(1)) * float(percent.group(2)) / 100)
        for pattern, sign in WORDS:
            s = re.sub(pattern, sign, s)
        # после «в квадрате» второго числа может не быть перед следующим знаком
        if re.fullmatch(rf"\s*{NUMBER}(?:\s*[-+*/^]\s*{NUMBER})+\s*", s):
            return reply(calculate(s))
    except ZeroDivisionError:
        return "На ноль не делю, даже ради тебя."
    except (OverflowError, ValueError, TypeError):
        return "Ой, слишком большое число для моих лапок."
    return None
