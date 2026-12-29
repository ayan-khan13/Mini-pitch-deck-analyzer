import argparse
from openai import APIError
from src.library import ROOT, SOURCES, compare, run_sample, save

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force",action="store_true")
    args = parser.parse_args()
    try:
        results = [run_sample(s,args.force) for s in SOURCES]
    except APIError as exc:
        raise SystemExit(f"OpenAI request failed ({type(exc).__name__}). Check model access, credentials and connectivity.") from None
    save(ROOT/"outputs/comparison.json",[compare(r) for r in results])


