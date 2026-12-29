"""Evaluate explicitly cited arithmetic in matching units and reporting periods."""
from math import isclose, prod
import re
from typing import Literal
from pydantic import Field
from .schema import Evidence, Record


class Quantity(Record):
    literal: str
    scale: Literal["one","thousand","million","billion","percent"]
    evidence: Evidence

    def number(self):
        token = re.sub(r"(?i)(billion|million|thousand|[kmb])$", "", self.literal.strip())
        token = token.replace(",", "").strip("$\u00a3\u20ac% ")
        return float(token)*{"one":1,"thousand":1e3,"million":1e6,"billion":1e9,"percent":0.01}[self.scale]


class Calculation(Record):
    claim: str
    operation: Literal["sum","product","ratio","growth"]
    inputs: list[Quantity] = Field(min_length=2)
    reported: Quantity
    comparable: bool
    approximate: bool


def check(calc, slides, valid):
    quantities = [*calc.inputs,calc.reported]
    if not calc.comparable or any(q.literal not in q.evidence.excerpt or not valid(q.evidence,slides) for q in quantities):
        return None
    try:
        values = [q.number() for q in calc.inputs]
        if calc.operation in ("ratio","growth") and len(values)!=2:
            return None
        expected = {"sum":lambda:sum(values),"product":lambda:prod(values),
                    "ratio":lambda:values[0]/values[1],"growth":lambda:values[1]/values[0]-1}[calc.operation]()
        actual = calc.reported.number()
    except (ValueError,ZeroDivisionError,OverflowError):
        return None
    if isclose(expected,actual,rel_tol=0.05 if calc.approximate else 0.005,abs_tol=1e-8):
        return None
    return dict(claim=calc.claim,category="arithmetic",severity="medium",verification_status="inconsistent",
                reason=f"Using the cited inputs gives {expected:g}; the slide reports {actual:g} in base units.",
                recommendation="Check the inputs, rounding and reporting period.",
                evidence=[q.evidence.model_dump() for q in quantities],
                source_slides=sorted({q.evidence.slide for q in quantities}))


