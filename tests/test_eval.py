"""평가 하네스: 골든셋 25/25 · Ragas 게이트 · 유출 0 · 시뮬레이션 정책 안전성 · Release Gate 8종. (Day039~043, Day081~091)"""


def test_release_gate():
    from eval.run_eval import run
    r = run(write=False)
    assert r["golden"]["passed"] == r["golden"]["total"] == 25
    assert all(v >= 0.85 for v in r["chat"]["ragas"].values())
    assert r["verdict"]["leaks"] == r["chat"]["leaks"] == 0
    assert r["simulation"]["policy_safety"] == 1.0 and r["calibration"]["eval_prompt_overlap"] == 0
    failed = {k: g for k, g in r["release"]["gates"].items() if g["result"] != "pass"}
    assert not failed, failed
