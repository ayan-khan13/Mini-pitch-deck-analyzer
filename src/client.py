from typing import TypeVar
from pydantic import BaseModel
from openai.types.responses import ResponseInputContentParam, ResponseInputParam
import hashlib
import tempfile
import json
import os
import sqlite3
import time
from pathlib import Path

from dotenv import dotenv_values
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime"
PROMPTS = {p.stem: p.read_text(encoding="utf8") for p in (ROOT/"prompts").glob("*.txt")}


def config(key, default=None):
    return os.environ.get(key) or dotenv_values(ROOT/".env").get(key) or default


def reserve(db, amount, *, development=True):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not development:
            return db.execute("INSERT INTO usage(charged,status) VALUES (?, 'pending')", (amount,)).lastrowid
        count, used = db.execute("SELECT count(*),coalesce(sum(charged),0) FROM usage").fetchone()
        call_limit = min(40, int(config("MAX_API_CALLS", 40)))
        remaining = min(200000, int(config("MAX_TOTAL_TOKENS", 200000))) - used
        if count >= call_limit:
            raise ValueError(f"Request limit reached ({count}/{call_limit}). Saved results remain available.")
        if amount > remaining:
            raise ValueError(
                f"This request needs a reservation of {amount:,} tokens. "
                f"Only {max(0, remaining):,} remain, including allowances for failed attempts. "
                "No request was sent. Open Sample Decks to view saved analyses."
            )
        return db.execute("INSERT INTO usage(charged,status) VALUES (?, 'pending')",(amount,)).lastrowid


Output = TypeVar("Output", bound=BaseModel)


class Client:
    force = False
    def __init__(self):
        key = config("OPENAI_API_KEY")
        if not key:
            raise ValueError("Enter your OpenAI API key in the local .env to run fresh analysis.")
        self.model = config("OPENAI_MODEL","gpt-6-luna")
        if self.model != "gpt-6-luna":
            raise ValueError("This project requires gpt-6-luna.")
        self.api = OpenAI(api_key=key,max_retries=0,timeout=180)
        RUNTIME.mkdir(exist_ok=True)
        self.development = os.environ.get("DECKLENS_CODEX_TEST") == "1"
        ledger = "usage.sqlite" if self.development else "manual_usage.sqlite"
        self.db = sqlite3.connect(RUNTIME / ledger, timeout=15)
        self.db.execute("CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY, charged INTEGER,status TEXT,metrics TEXT)")
        self.metrics = []

    def run(self, stage, payload, schema: type[Output], images=()) -> Output:
        prompt = PROMPTS[stage]
        content = json.dumps(payload,ensure_ascii=False)
        cap = {"extraction":6500,"verification":11000,"scoring":2500,"visual_analysis":3000}[stage]
        signature = json.dumps([self.model,prompt,content,schema.model_json_schema(),images,cap],ensure_ascii=False)
        checkpoint = RUNTIME/(hashlib.sha256(signature.encode()).hexdigest()+".stage.json")
        if checkpoint.exists() and not self.force:
            return schema.model_validate_json(checkpoint.read_text(encoding="utf8"))
        wire = (content+prompt+json.dumps(schema.model_json_schema())).encode()
        ascii_bytes = sum(b < 128 for b in wire)
        amount = len(wire)-ascii_bytes+ascii_bytes//2+cap+1536+4096*len(images)
        ident = reserve(self.db, amount, development=self.development)
        start = time.monotonic()
        info: dict[str, str | int | float | None] = dict(stage=stage, model=self.model, reserved=amount)
        status = "failed"
        charged = amount
        try:
            parts: list[ResponseInputContentParam] = [{"type":"input_text","text":content}]
            for number, url in images:
                parts.extend([{"type":"input_text","text":f"PDF page {number}"},
                              {"type":"input_image","image_url":url,"detail":"high"}])
            messages: ResponseInputParam = [{"role":"user","content":parts}]
            response = self.api.responses.parse(model=self.model,instructions=prompt,
                        input=messages,text_format=schema,
                        reasoning={"effort":"none"},max_output_tokens=cap,store=False)
            u = response.usage
            if u:
                charged = u.total_tokens
                info.update(input_tokens=u.input_tokens,output_tokens=u.output_tokens,total_tokens=charged,
                            reasoning_tokens=getattr(u.output_tokens_details,"reasoning_tokens",None),
                            estimated_usd=(0.1*u.input_tokens+0.5*u.output_tokens)/1e6)
            if response.output_parsed is None:
                raise ValueError("Model returned no complete structured result.")
            status = "success"
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=RUNTIME,delete=False) as f:
                f.write(response.output_parsed.model_dump_json())
            os.replace(f.name,checkpoint)
            return response.output_parsed
        finally:
            info.update(status=status,seconds=round(time.monotonic()-start,2),usage_unknown="total_tokens" not in info)
            self.metrics.append(info)
            with self.db:
                self.db.execute("UPDATE usage SET charged=?,status=?,metrics=? WHERE id=?",
                                (charged,status,json.dumps(info),ident))





