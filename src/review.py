
from .schema import Review
from .arithmetic import Calculation

class AuditedReview(Review):
    calculations: list[Calculation]

