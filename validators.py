"""Shared input checks for the B2B / booking / review modules. Every failure is a ValueError with a user-facing message."""
import re

PHONE = re.compile(r"\+?[0-9 ()-]{7,20}")
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,120}\.[^@\s.]{2,}")


def text(value, label, lo=0, hi=200, multiline=False):
    if value is None:
        value = ""
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{label}: жарамсыз мән")
    value = value.strip() if multiline else " ".join(value.split())
    if len(value) < lo:
        raise ValueError(f"{label}: кемінде {lo} таңба енгізіңіз" if lo > 1 else f"{label}: толтырыңыз")
    if len(value) > hi:
        raise ValueError(f"{label}: ұзындығы {hi} таңбадан аспауы керек")
    return value


def positive_int(value, label):
    # bool is an int subclass: reject it explicitly
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label}: жарамсыз нөмір")
    return value


def phone(value, label="Телефон"):
    value = text(value, label, 1, 20)
    if not PHONE.fullmatch(value) or sum(c.isdigit() for c in value) < 7:
        raise ValueError(f"{label}: пішімі +7 777 123 45 67")
    return value


def email(value, label="Email"):
    value = text(value, label, 5, 190)
    if not EMAIL.fullmatch(value):
        raise ValueError(f"{label}: пішімі дұрыс емес")
    return value
