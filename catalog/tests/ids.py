"""ID 검사의 공통 로직: 매핑(notes/FEATURE_MAP.md)과 테스트 주석의 기능 ID · 테스트 ID를 맞춰 본다.

규칙은 CLAUDE.md 「ID 규칙」이다. test_2_ids.py(catalog) · test_3_ids.py(reservations)가 함께 쓴다.
"""

import ast
import re
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
MAP_FILE = APP / "notes" / "FEATURE_MAP.md"

DOMAIN = r"(?:CATALOG|PRICING|PICKUP|COMMON)"
FEATURE_ID = re.compile(rf"F-{DOMAIN}-(?!000)\d{{3}}")
TEST_ID = re.compile(rf"T-{DOMAIN}-(?!000)\d{{3}}-(?:FUNC|REG|INT|PERF)-(?!000)\d{{3}}")
MAP_TEST = re.compile(r"(\S+)\s*→\s*`([\w.]+)`")
ANY_ID = re.compile(r"(?<![\w-])[FT]-[A-Z]+-[\w-]*\d[\w-]*")
# 이 파일들의 테스트는 주석에 ID가 있어야 한다. 문제 1의 테스트는 ID 규칙보다 먼저 고정돼 ID가 없어도 된다.
ID_REQUIRED = re.compile(r"test_[23]_")


def read_map(text):
    """표의 행마다 (기능 ID, 테스트 칸 글자)."""
    rows = []
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or cells[0] == "기능 ID" or set(cells[0]) <= set("-: "):
            continue
        rows.append((cells[0], cells[3] if len(cells) == 5 else None))
    return rows


def map_tests(rows):
    """[(기능 ID, 테스트 ID, 테스트 라벨)] — 테스트 칸이 빈 행은 건너뛴다."""
    return [
        (feature, test_id, label)
        for feature, cell in rows
        if cell not in (None, "", "-", "—")
        for entry in cell.split("<br>")
        for test_id, label in MAP_TEST.findall(entry)
    ]


def map_errors(text):
    """매핑 자체의 오류: 행 모양 · ID 형식 · 중복 · 기능 ID와 테스트 ID의 어긋남."""
    rows = read_map(text)
    errors = []
    for feature, cell in rows:
        if cell is None:
            errors.append(f"{feature}: 칸이 5개가 아니다")
            continue
        if not FEATURE_ID.fullmatch(feature):
            errors.append(f"기능 ID 형식이 아니다: {feature}")
        if cell in ("", "-", "—"):
            continue
        entries = [entry for entry in cell.split("<br>") if entry.strip()]
        for entry in entries:
            if not MAP_TEST.fullmatch(entry.strip()):
                errors.append(f"{feature}: 「ID → `이름`」 꼴이 아니다: {entry.strip()}")
    tests = map_tests(rows)
    for feature, test_id, _ in tests:
        if not TEST_ID.fullmatch(test_id):
            errors.append(f"테스트 ID 형식이 아니다: {test_id}")
        elif not test_id.startswith("T-" + feature[2:] + "-"):
            errors.append(f"{test_id}의 도메인 · 번호가 기능 ID {feature}와 다르다")
    for title, values in (
        ("기능 ID", [feature for feature, _ in rows]),
        ("테스트 ID", [test_id for _, test_id, _ in tests]),
        ("테스트 이름", [label for _, _, label in tests]),
    ):
        errors += [f"{title} 중복: {value}" for value, count in Counter(values).items() if count > 1]
    return errors


def source_tests(app, stem, source):
    """테스트 파일 하나의 [(라벨, 바로 위 주석 한 줄)]."""
    lines = source.splitlines()
    found = []
    for cls in (node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)):
        for node in cls.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                above = lines[first - 2].strip() if first >= 2 else ""
                found.append((f"{app}.tests.{stem}.{cls.name}.{node.name}", above if above.startswith("#") else ""))
    return found


def comment_errors(text, app, tests):
    """매핑과 테스트 주석이 어긋나는 곳. tests는 그 앱의 [(라벨, 주석)]."""
    mapped = {label: (feature, test_id) for feature, test_id, label in map_tests(read_map(text))}
    existing = {label for label, _ in tests}
    errors = [
        f"매핑에 있는 테스트가 없다: {label}"
        for label in mapped
        if label.startswith(f"{app}.") and label not in existing
    ]
    used = Counter()
    for label, comment in tests:
        ids = ANY_ID.findall(comment)
        required = bool(ID_REQUIRED.match(label.split(".")[2]))
        if not ids and not required:
            continue
        features = [i for i in ids if i.startswith("F-")]
        test_ids = [i for i in ids if i.startswith("T-")]
        used.update(test_ids)
        if len(features) != 1 or len(test_ids) != 1:
            errors.append(f"{label}: 주석에 기능 ID와 테스트 ID가 하나씩 있어야 한다(지금: {ids or '없음'})")
        elif not FEATURE_ID.fullmatch(features[0]) or not TEST_ID.fullmatch(test_ids[0]):
            errors.append(f"{label}: 주석의 ID 형식이 틀렸다: {features[0]} · {test_ids[0]}")
        elif label not in mapped:
            errors.append(f"{label}: ID가 {features[0]} · {test_ids[0]}인데 매핑에 이 테스트가 없다")
        elif mapped[label] != (features[0], test_ids[0]):
            errors.append(f"{label}: 주석 {features[0]} · {test_ids[0]} ≠ 매핑 {' · '.join(mapped[label])}")
    errors += [f"주석의 테스트 ID 중복: {value}" for value, count in used.items() if count > 1]
    return errors


def check(app):
    """매핑 전체와 그 앱의 테스트 파일을 검사해 오류 목록을 돌려준다."""
    text = MAP_FILE.read_text(encoding="utf-8")
    tests = []
    for file in sorted((APP / app / "tests").glob("test_*.py")):
        if not file.stem.endswith("_ids"):
            tests += source_tests(app, file.stem, file.read_text(encoding="utf-8"))
    return map_errors(text) + comment_errors(text, app, tests)
