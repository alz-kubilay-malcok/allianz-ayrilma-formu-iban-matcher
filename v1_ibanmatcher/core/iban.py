import re


def levenshtein_distance(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)

    if len(s2) == 0:
        return len(s1)

    previous_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def find_pages_with_text(pages, keywords=None):
    if not keywords:
        return []
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(k) for k in keywords) + r")\b",
        re.IGNORECASE | re.MULTILINE,
    )
    return [page_num for page_num, text in enumerate(pages) if pattern.search(text)]


def fix_ocr_errors(text):
    if not text:
        return text
    corrections = {
        "S": "5",
        "s": "5",
        "O": "0",
        "o": "0",
        "I": "1",
        "i": "1",
        "l": "1",
        "B": "8",
    }
    for wrong, right in corrections.items():
        text = text.replace(wrong, right)
    return text


def check_iban_legitimacy(iban):
    if not iban:
        return False
    # Türk IBAN'ı: TR + 24 hane (2 check digit + 22 bank/hesap), tamamı rakam
    if len(iban) == 26 and iban.startswith("TR") and iban[2:].isdigit():
        return True
    return False


def clean_iban_candidate(candidate):
    if not candidate:
        return None
    corrected = fix_ocr_errors(candidate)
    cleaned = re.sub(r"\s", "", corrected)
    match = re.match(r"(TR\d{2}[A-Z0-9]{22})", cleaned, re.IGNORECASE)
    if not match:
        return None
    iban = match.group(1).upper()[:26]
    if len(iban) == 26 and iban.startswith("TR") and iban[2:].isdigit():
        return iban
    return None


def compare_ibans(digital_iban: str | None, boxed_iban: str | None, distance_threshold: int) -> bool:
    if digital_iban and boxed_iban:
        distance = levenshtein_distance(digital_iban[2:], boxed_iban[2:])
        return distance <= distance_threshold
    # Kutu yoksa karsilastirma yok. Sistem IBAN'i varsa true: karsi taraf iban1_ai yapistirir.
    if digital_iban:
        return True
    return False


def iban_paste_output(is_match, digital_iban: str | None, boxed_iban: str | None) -> dict:
    """Karşı taraf flag'e göre yapıştırır: true -> iban1_ai, false -> iban2_ai."""
    return {
        "iban_match": is_match,
        "iban1_ai": digital_iban or "",
        "iban2_ai": boxed_iban or "",
    }
