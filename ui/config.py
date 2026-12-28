"""Отключение необязательных панелей перед показом."""
TEAM = "404 syndicate"
QUALITY = GROUPS = REVIEW = ASSISTANT = REPORT = CRYPTO = LINKERS = NORMAL = True
COMPARE = TIME_MACHINE = JOURNEY = FINGERPRINT = BOARD = True
PRESENTATION = FINDER = WHAT_IF = True
MANUAL_DEFAULT = False


def flags():
    return {name.lower(): value for name, value in globals().items()
            if name.isupper() and isinstance(value, bool)}
