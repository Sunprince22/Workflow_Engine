"""Short ways to build workflows and do steps in tests."""


def flow(*steps, name="flow", **more):
    return {"name": name, "steps": list(steps), **more}


def step(id, *needs, **more):
    return {"id": id, "task": "t", "needs": list(needs), **more}


def begin(engine, *steps, run_input=None, **more):
    engine.register(flow(*steps, **more))
    return engine.start("flow", run_input)


def states(engine, run_id):
    return {s["id"]: s["status"] for s in engine.run(run_id)["steps"]}


def event_types(engine, run_id):
    return [e["type"] for e in engine.run(run_id)["events"]]


def do(engine, output=None, tasks=("t", "undo")):
    """Take the next step and finish it. Gives back what was handed out."""
    claim = engine.claim("w", tasks)
    assert claim, "there was nothing to do"
    assert engine.complete(claim, output)
    return claim


def do_all(engine):
    """Do every step that can be done now. Gives back their names in order."""
    names = []
    while claim := engine.claim("w", ("t", "undo")):
        engine.complete(claim)
        names.append(claim.step_id)
    return names
