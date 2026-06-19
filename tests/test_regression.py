"""
H-Beam Takeoff 정확도 회귀 테스트 (정답 기반).

목적: takeoff_analysis.analyze_dxf_json() 의 검출 결과를 도면별 정답(ground_truth.json)과
비교해, 검출 정확도(recall)와 과검(false positive)이 목표치(golden_baseline.json) 안에
들어오는지 자동으로 검증한다. 일반화 리팩터링 중 한 도면을 고치다 다른 도면이 조용히
나빠지는 "두더지 잡기"를 잡아내는 가드레일.

측정 방식:
  - 검출된 columns + beams 를 부호별로 합산(기둥/보 구분 없이 '부호별 개수')하여
    정답의 부호별 개수와 비교한다. (column/beam 분류 모호성을 피하기 위함)
  - 앵글/가새(CBR·L단면)는 시스템 범위 밖이라 양쪽 모두 제외한다.
  - recall = sum(min(검출, 정답)) / sum(정답)
  - over   = sum(max(검출 - 정답, 0))  (false positive 합계)

도면 파일은 기밀이라 레포에 없다. 실제 경로는 tests/sample_paths.json(gitignore)에서 읽고,
경로가 없거나 파일이 없으면 해당 도면은 skip 한다.

실행:  python -m pytest tests/ -v
"""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from takeoff_analysis import analyze_dxf_json  # noqa: E402

TESTS_DIR = Path(__file__).resolve().parent

# 정답 데이터는 외부공유금지라 공개 레포에 포함되지 않는다(.gitignore). 로컬에 있으면 정확도
# 검증을 수행하고, 없으면(예: 공개 레포 clone) 조용히 skip 한다.
def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

GROUND_TRUTH = _load_json(TESTS_DIR / "ground_truth.json") or {}
_targets_doc = _load_json(TESTS_DIR / "golden_baseline.json") or {}
TARGETS = _targets_doc.get("targets", {})

_paths_file = TESTS_DIR / "sample_paths.json"
SAMPLE_PATHS = (
    json.loads(_paths_file.read_text(encoding="utf-8")) if _paths_file.exists() else {}
)

# 범위 밖(앵글/가새) 부호 접두사 — 검출/정답 양쪽에서 제외
OUT_OF_SCOPE_PREFIXES = ("CBR",)

_cache: dict = {}


def _norm(s) -> str:
    return str(s).upper().strip().replace(" ", "")


def _in_scope(mark: str) -> bool:
    return not _norm(mark).startswith(OUT_OF_SCOPE_PREFIXES)


def _detected_counts(name: str) -> dict:
    """도면을 분석해 부호별 검출 개수(범위 내)를 반환. 파일 없으면 skip."""
    path = SAMPLE_PATHS.get(name)
    if not path:
        pytest.skip(f"'{name}' 경로가 tests/sample_paths.json 에 없음")
    if not Path(path).exists():
        pytest.skip(f"도면 파일 없음: {path}")

    if name not in _cache:
        result = analyze_dxf_json(str(path))
        assert "error" not in result, f"{name} 분석 오류: {result.get('error')}"
        # 적산 비대상(보조 뷰) 시트의 부재는 합산에서 제외 — 비구도/입면도 등은 평면도에
        # 이미 계상한 부재를 다른 방향에서 재차 그린 중복이다(takeoff_analysis.is_takeoff_sheet).
        non_takeoff = {
            s["id"] for s in result.get("sheets", []) if not s.get("in_takeoff", True)
        }
        counts: dict = {}
        for item in result.get("columns", []) + result.get("beams", []):
            if item.get("sheet_id") in non_takeoff:
                continue
            mk = _norm(item.get("text", ""))
            if mk and _in_scope(mk):
                counts[mk] = counts.get(mk, 0) + 1
        _cache[name] = counts
    return _cache[name]


def _score(name: str):
    """recall, over, (truth_total, detected_total) 계산."""
    truth = {
        _norm(m): c
        for m, c in GROUND_TRUTH.get(name, {}).items()
        if not m.startswith("_") and _in_scope(m)
    }
    det = _detected_counts(name)
    truth_total = sum(truth.values())
    matched = sum(min(det.get(m, 0), c) for m, c in truth.items())
    over = sum(max(det.get(m, 0) - truth.get(m, 0), 0) for m in det)
    recall = matched / truth_total if truth_total else 0.0
    return recall, over, truth_total, sum(det.values())


_CASES = sorted((k, v) for k, v in TARGETS.items() if not k.startswith("_"))


@pytest.mark.parametrize("name, target", _CASES)
def test_detection_accuracy(name, target):
    """검출 recall 이 목표 이상, 과검이 한도 이하인지 확인."""
    recall, over, truth_total, det_total = _score(name)
    assert recall >= target["min_recall"], (
        f"{name} recall 하락: {recall:.0%} < 목표 {target['min_recall']:.0%} "
        f"(정답 {truth_total}, 검출 {det_total})"
    )
    assert over <= target["max_over"], (
        f"{name} 과검 증가: {over} > 한도 {target['max_over']} "
        f"(정답 {truth_total}, 검출 {det_total})"
    )
