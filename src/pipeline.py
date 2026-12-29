import base64
import json
import os
import re
import tempfile
import time
import unicodedata
from pathlib import Path

import pymupdf
from dotenv import load_dotenv

from .client import ROOT, RUNTIME, PROMPTS, Client
from .pdf import digest, extract, render, ocr_command
from .schema import Evidence, Fields, Grades, IndexedGrades, Vision
from .review import AuditedReview
from .arithmetic import check
from .result import Result, finalize

RUBRIC = {
    "team":{"Relevant experience":3,"Technical and business capabilities":3,"Complementary responsibilities":2,"Achievements":2},
    "market":{"Opportunity":3,"Target customers":2,"Sizing methodology":3,"Sources":2},
    "traction":{"Adoption":3,"Commercial validation":3,"Growth":2,"Supporting evidence":2},
    "clarity":{"Problem":2,"Solution":2,"Business model":2,"Presentation":2,"Funding objectives":2}
}


def save(path, obj):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf8",delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
    os.replace(f.name,path)


def normal(text):
    return " ".join(unicodedata.normalize("NFKC",text).casefold().split())


def valid(ref, slides):
    if not 1 <= ref.slide <= len(slides):
        return False
    page = slides[ref.slide-1]
    source = "\n".join(page["visual_observations"]) if ref.kind=="visual" else page[ref.kind+"_text"]
    return bool(normal(ref.excerpt)) and normal(ref.excerpt) in normal(source)


def findings(fields, slides):
    errors = []
    for name, section in fields:
        for fact in section.value or []:
            numbers = re.findall(r"[$€£]?\d[\d,.]*%?",fact.value)
            quotes = " ".join(e.excerpt for e in fact.evidence)
            if any(not valid(e,slides) for e in fact.evidence) or any(n.rstrip(".,") not in quotes for n in numbers):
                errors.append([name, fact.value])
    return errors


def scores(grades, slides):
    result = {}
    for key, grade in grades:
        rubric = RUBRIC[key]
        points = dict(zip(rubric,grade.points,strict=True))
        if any(not 0<=v<=rubric[k] for k,v in points.items()):
            raise ValueError(f"Invalid {key} subcriterion score")
        if (sum(points.values()) and not grade.citations) or any(not valid(e,slides) for e in grade.citations):
            raise ValueError(f"Unverified {key} score citation")
        result[key] = dict(score=sum(points.values()),breakdown=points,evidence=grade.evidence,
                           source_slides=sorted({e.slide for e in grade.citations}),missing=grade.missing,
                           citations=[e.model_dump() for e in grade.citations])
    return result


def analyze(data, filename, name, url=None, force=False, progress=lambda s: None):
    load_dotenv(ROOT/".env")
    start = time.monotonic()
    sha = digest(data)
    versions = {k:digest(v.encode()) for k,v in PROMPTS.items()}
    fingerprint = [sha,versions,RUBRIC,"1.0","gpt-6-luna",ocr_command(),name,filename,url,
                   {p.name:digest(p.read_bytes()) for p in (ROOT/"src").glob("*.py")},
                   os.getenv("MAX_PAGES"),os.getenv("MAX_PDF_MB")]
    cache = RUNTIME/(digest(json.dumps(fingerprint,sort_keys=True).encode())+".json")
    if cache.exists() and not force:
        return Result.model_validate_json(cache.read_text(encoding="utf8")).model_dump()
    client = Client()
    client.force = force
    try:
        progress("Reading PDF text and images")
        slide_key = digest(json.dumps([sha,versions["visual_analysis"],ocr_command(),digest((ROOT/"src/pdf.py").read_bytes()),client.model],sort_keys=True).encode())
        slide_path = RUNTIME/(slide_key+".slides.json")
        if slide_path.exists() and not force:
            slides = json.loads(slide_path.read_text(encoding="utf8"))
        else:
            slides = extract(data)
            selected = [s["slide_number"] for s in slides if s["needs_vision"]]
            with pymupdf.open(stream=data,filetype="pdf") as doc:
                for i in range(0,len(selected),4):
                    batch = selected[i:i+4]
                    progress(f"Inspecting visual evidence on pages {batch}")
                    images = [(n,"data:image/jpeg;base64,"+base64.b64encode(render(doc[n-1],1600).tobytes("jpeg")).decode()) for n in batch]
                    vision = client.run("visual_analysis",batch,Vision,images)
                    if sorted(o.slide for o in vision.slides)!=batch:
                        raise ValueError("Visual response page identifiers differ from input")
                    for o in vision.slides:
                        slides[o.slide-1]["visual_observations"] = o.observations
            save(slide_path,slides)
        pages = [{k:s[k] for k in ("slide_number","native_text","ocr_text","visual_observations")} for s in slides]
        progress("Extracting seven fields")
        fields = client.run("extraction",pages,Fields)
        progress("Checking citations and claims")
        review = client.run("verification",dict(pages=pages,fields=fields.model_dump(),issues=findings(fields,slides)),AuditedReview)
        issues = findings(review.extracted_fields,slides)
        sections = review.extracted_fields.model_dump()
        for key, section in sections.items():
            refs = [e for f in section["value"] or [] for e in f["evidence"]]
            section["source_slides"] = sorted({e["slide"] for e in refs if 1<=e["slide"]<=len(slides)})
            if any(k==key for k,_ in issues):
                section["status"]="uncertain"
        flags = []
        for flag in review.flags:
            value = flag.model_dump()
            value["source_slides"]=sorted({e.slide for e in flag.evidence if valid(e,slides)})
            if any(not valid(e,slides) for e in flag.evidence):
                value["verification_status"]="uncertain"
            if value not in flags:
                flags.append(value)
        for calculation in review.calculations:
            flag = check(calculation, slides, valid)
            if flag and not any(f["claim"] == flag["claim"] for f in flags):
                flags.append(flag)
        progress("Scoring the evidence")
        catalog = []
        for page in slides:
            for kind in ("native","ocr","visual"):
                lines = page["visual_observations"] if kind=="visual" else page[kind+"_text"].splitlines()
                catalog.extend(Evidence(slide=page["slide_number"],kind=kind,excerpt=line)
                               for line in lines if line.strip())
        if len(catalog)>300:
            cited = [e for _,section in review.extracted_fields for fact in section.value or [] for e in fact.evidence]
            cited.extend(e for flag in review.flags for e in flag.evidence)
            catalog = list({(e.slide,e.kind,e.excerpt): e for e in cited if valid(e,slides)}.values())
        indexed = client.run("scoring",dict(evidence_catalog={i:e.model_dump() for i,e in enumerate(catalog)},
                             fields=sections,flags=flags,rubric=RUBRIC),IndexedGrades)
        grade_rows = {}
        for key, grade in indexed:
            ids = grade.evidence_ids
            if any(i < 0 or i >= len(catalog) for i in ids):
                raise ValueError("Score refers to an unknown evidence identifier")
            grade_rows[key] = dict(points=grade.points,evidence=grade.evidence,missing=grade.missing,
                                   citations=[catalog[i] for i in ids])
        grades = Grades(**grade_rows)
        ratings = scores(grades,slides)
        result = dict(schema_version="1.0",deck_metadata=dict(startup_name=name,filename=filename,sha256=sha,
                      total_slides=len(slides),source_url=url,model=client.model,prompt_hashes=versions),
                      extracted_fields=sections,scores=ratings,overall_score=sum(g["score"] for g in ratings.values())/4,
                      flags=flags,validation_summary=dict(unverified_facts=issues),processing_metrics=dict(
                      requests=client.metrics,seconds=round(time.monotonic()-start,2)),
                      limitations=["Visual observations are interpretations. Citations use one-based PDF pages."])
        result = finalize(result,slides,valid)
        save(cache,result)
        return result
    finally:
        client.db.close()
        client.api.close()







