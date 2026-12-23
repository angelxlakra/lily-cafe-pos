"""Short ways to write plans in the Ask tests."""

from app.ask.router import BlockOut, RouterDecision

PREVIOUS = {"kind": "previous"}


def named(name):
    return {"kind": "named", "name": name}


def month(m, year=2026):
    return {"kind": "month", "year": year, "month": m}


def on(day):
    return {"kind": "day", "date": day}


def dates(start, end):
    return {"kind": "range", "start": start, "end": end}


def scope(kind="all", name=None):
    return {"kind": kind, "name": name}


def side(period=None, kind="all", name=None):
    return {"scope": scope(kind, name), "period": period}


def block(type, **fields):
    return BlockOut(**{**dict.fromkeys(BlockOut.model_fields), "type": type, **fields})


def plan(*blocks, action="answer", message=None, closest=()):
    return RouterDecision(action=action, blocks=list(blocks), message=message, closest=list(closest))


class FakeRouter:
    """Stands in for the model with one canned plan."""

    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    def decide(self, question, previous, today, previous_question=None):
        self.calls.append((question, previous, today, previous_question))
        return self.decision
