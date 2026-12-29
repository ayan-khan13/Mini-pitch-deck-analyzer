import json
from .client import ROOT
from .pdf import digest
from .pipeline import analyze, save

SOURCES = json.loads((ROOT/"data/sources.json").read_text())
SAMPLES = ROOT/"data/sample_decks"


def output_path(source):
    slug = {"Airbnb":"airbnb","UberCab":"uber"}[source["startup_name"]]
    return ROOT/"outputs"/(slug+"_analysis.json")


def run_sample(source, force=False, progress=print):
    data = (SAMPLES/source["filename"]).read_bytes()
    if digest(data)!=source["sha256"]:
        raise ValueError("Sample PDF differs from the recorded version.")
    result = analyze(data,source["filename"],source["startup_name"],source["source_url"] or source["reference_url"],
                     force,progress)
    save(output_path(source),result)
    return result


def compare(result):
    return {"Deck":result["deck_metadata"]["startup_name"],
            **{k.title():v["score"] for k,v in result["scores"].items()},
            "Overall":result["overall_score"],
            "Unsupported":sum(f["verification_status"]=="unsupported" for f in result["flags"]),
            "Inconsistent":sum(f["verification_status"]=="inconsistent" for f in result["flags"]),
            "Fields with supported evidence / 7":sum(v["status"] in ("found","partial") for v in result["extracted_fields"].values())}

