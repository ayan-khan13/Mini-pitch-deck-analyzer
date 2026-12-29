import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import pymupdf
import streamlit as st

from src.client import config
from src.library import ROOT, SOURCES, SAMPLES, compare, output_path, run_sample
from src.pdf import render
from src.pipeline import analyze
from src.result import Result

st.set_page_config(page_title="DeckLens AI",layout="wide")
st.sidebar.title("DeckLens AI")
mode = st.sidebar.radio("Workspace",["Sample Decks","Analyze Your Deck","Compare Decks"])
library = st.session_state.setdefault("analyses",{})
files = st.session_state.setdefault("uploads",{})
for s in SOURCES:
    if output_path(s).exists():
        library[s["startup_name"]] = Result.model_validate_json(output_path(s).read_text(encoding="utf8")).model_dump()


def preview(data, n):
    with pymupdf.open(stream=data,filetype="pdf") as doc:
        st.image(render(doc[n-1],1000).tobytes("png"),caption=f"PDF page {n}")


def display(r, data):
    m = r["deck_metadata"]
    st.header(m["startup_name"])
    st.caption(f'{m["total_slides"]} slides · Overall score {r["overall_score"]:.2f} / 10')
    for col,(category,g) in zip(st.columns(4),r["scores"].items()):
        col.metric(category.title(),f'{g["score"]} / 10')
    facts, ratings, flags, export = st.tabs(["Extracted fields","Score evidence","Claim review","JSON & usage"])
    with facts:
        for name,field in r["extracted_fields"].items():
            with st.expander(f'{name.replace("_"," ").title()} · {field["status"]}'):
                for fact in field["value"] or []:
                    st.write(fact["value"])
                    for e in fact["evidence"]:
                        st.caption(f'Page {e["slide"]} · {e["kind"]} · {e["verification"]} · {e["excerpt"]}')
                if not field["value"]:
                    st.write("No supported value in this deck.")
        if data:
            preview(data,st.number_input("Inspect PDF page",1,m["total_slides"],key=m["sha256"]))
        elif m["source_url"]:
            st.link_button("Public source",m["source_url"])
    with ratings:
        for key,g in r["scores"].items():
            st.subheader(key.title())
            st.write(g["evidence"]," · Pages",g["source_slides"])
            st.table(pd.Series(g["breakdown"],name="Points"))
            st.caption(g["missing"])
    with flags:
        if not r["flags"]:
            st.write("No flags recorded.")
        for f in r["flags"]:
            st.write(f['claim'])
            st.caption(f'{f["severity"]} · {f["verification_status"]} · Pages {f["source_slides"]}')
            st.write(f["reason"],f["recommendation"])
        if any(s["sha256"]==m["sha256"] for s in SOURCES):
            audit = json.loads((ROOT/"data/ground_truth/review.json").read_text(encoding="utf8"))
            if m["startup_name"] in audit:
                st.info("Independent sample review · "+audit[m["startup_name"]]["review"])
    with export:
        st.download_button("Download JSON",json.dumps(r,indent=2,ensure_ascii=False),m["sha256"][:12]+".json","application/json")
        st.json(r,expanded=False)


try:
    if mode == "Sample Decks":
        st.title("Sample decks")
        s = st.selectbox("Company",SOURCES,format_func=lambda s:s["startup_name"])
        name = s["startup_name"]
        path = SAMPLES/s["filename"]
        st.caption(f'{s["total_slides"]} pages · {s["filename"]}')
        st.link_button("View public source",s["source_url"] or s["reference_url"])
        if st.button("Re-analyze PDF" if name in library else "Generate analysis",
                     disabled=not(path.exists() and config("OPENAI_API_KEY"))):
            with st.status("Analyzing sample") as status:
                library[name] = run_sample(s,True,status.write)
        if name in library:
            display(library[name],path.read_bytes() if path.exists() else None)
        else:
            st.info("Analysis pending. Add an API key to generate the saved sample.")
            if path.exists():
                preview(path.read_bytes(),st.number_input("Inspect PDF page",1,s["total_slides"]))
    elif mode == "Analyze Your Deck":
        st.title("Analyze your deck")
        upload = st.file_uploader("Public pitch deck",type="pdf")
        url = st.text_input("Public source URL (optional)")
        allowed = st.checkbox("This deck is public and I have permission to submit it.")
        submitted = st.button("Analyze deck", disabled=upload is None or not allowed)
        if submitted and upload is not None and allowed:
            data = upload.getvalue()
            with st.status("Analyzing deck") as status:
                r = analyze(data,Path(upload.name).name,Path(upload.name).stem,url or None,progress=status.write)
            key = upload.name+" · "+r["deck_metadata"]["sha256"][:8]
            library[key],files[key] = r,data
            st.session_state["selected_upload"]=key
        key = st.session_state.get("selected_upload")
        if key:
            display(library[key],files[key])
    else:
        st.title("Compare decks")
        if len(library)<2:
            st.info("Analyze two decks to compare their evidence and scores.")
        else:
            keys = st.multiselect("Choose two decks",library.keys(),default=list(library)[:2],max_selections=2)
            if len(keys)==2:
                rows = pd.DataFrame([dict(compare(library[k]),Deck=k) for k in keys])
                st.dataframe(rows,hide_index=True)
                chart = rows.melt(id_vars="Deck",value_vars=["Team","Market","Traction","Clarity"],var_name="Category",value_name="Score")
                st.plotly_chart(px.bar(chart,x="Category",y="Score",color="Deck",barmode="group",range_y=[0,10]))
                for col,k in zip(st.columns(2),keys):
                    col.subheader(k)
                    for cat,g in library[k]["scores"].items():
                        col.write(f'{cat.title()} · {g["evidence"]}')
                        col.caption(g["missing"])
except Exception as exc:
    st.error(str(exc) if isinstance(exc,(ValueError,FileNotFoundError)) else
             f"Analysis stopped ({type(exc).__name__}). Check PDF readability, model access and the local usage ledger.")



