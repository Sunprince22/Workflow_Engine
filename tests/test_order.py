"""Steps run in the right order and pass their results on."""
from helpers import begin, step


def test_steps_run_in_order_and_side_by_side(engine):
    run_id = begin(engine, step("a"), step("b", "a"), step("c", "a"), step("d", "b", "c"))
    a = engine.claim("w1", ["t"])
    assert a.step_id == "a" and engine.claim("w2", ["t"]) is None
    engine.complete(a)
    b, c = engine.claim("w1", ["t"]), engine.claim("w2", ["t"])
    assert {b.step_id, c.step_id} == {"b", "c"}
    engine.complete(b)
    assert engine.claim("w1", ["t"]) is None
    engine.complete(c)
    engine.complete(engine.claim("w1", ["t"]))
    assert engine.run(run_id)["status"] == "done"


def test_outputs_flow_into_later_steps(engine):
    begin(engine, step("a"), step("b", "a", input={"n": "${steps.a.output.deep.n}", "who": ["${input.who}"], "fixed": 1}), run_input={"who": "Asha"})
    engine.complete(engine.claim("w", ["t"]), {"deep": {"n": 7}})
    assert engine.claim("w", ["t"]).input == {"n": 7, "who": ["Asha"], "fixed": 1}


def test_a_missing_value_fails_the_run_with_a_clear_reason(engine):
    run_id = begin(engine, step("a", input="${input.nothing}"))
    assert engine.claim("w", ["t"]) is None
    assert engine.run(run_id)["status"] == "failed" and "has no value" in engine.run(run_id)["steps"][0]["error"]


def test_workers_only_take_tasks_they_know(engine):
    begin(engine, step("a"))
    assert engine.claim("w", ["something-else"]) is None and engine.claim("w", []) is None
