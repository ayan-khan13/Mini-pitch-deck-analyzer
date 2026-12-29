"""Recompute structural metrics without calling an API or using private uploads."""
import json

from src.library import ROOT, SOURCES, output_path
from src.result import Result


def main():
    truth = json.loads((ROOT/"data/ground_truth/reference.json").read_text(encoding="utf8"))
    manual = json.loads((ROOT/"data/ground_truth/review.json").read_text(encoding="utf8"))
    for source in SOURCES:
        r = Result.model_validate_json(output_path(source).read_text(encoding="utf8"))
        name = r.deck_metadata.startup_name
        fields = list(r.extracted_fields)
        citations = [e for _,s in fields for f in s.value or [] for e in f.evidence]
        print(name)
        print("Fields with a value:", sum(bool(s.value) for _,s in fields), "/",len(fields))
        print("Reference page present:",sum(truth[name][key][0] in s.source_slides for key,s in fields),"/",len(fields))
        print("Matched field excerpts:",sum(e.verification=="matched" for e in citations),"/",len(citations))
        print("Scores in bounds:",sum(0<=s.score<=10 for _,s in r.scores),"/ 4")
        print("Manually identified false-positive flags:",len(manual[name]["false_positive_flags"]),"/",len(r.flags))


if __name__=="__main__":
    main()

