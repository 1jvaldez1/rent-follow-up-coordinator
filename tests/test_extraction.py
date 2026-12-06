"""B7: the LLM adapter, E6 extraction, the evaluation, the gate and the outage test.

No test calls a GenAI service. Replies come from fake clients defined here, or from a
recording saved by scripts/evaluate_extraction.py --record.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from rent_coordinator import llm
from rent_coordinator.case_engine import CaseEngine
from rent_coordinator.demo import DATA, REVIEWER, load_november
from rent_coordinator.evaluation import genai_predictions, load_answer_key, score
from rent_coordinator.extraction import (FormatError, Gate, check_reply, extract_pending, resolve_amount,
                                         resolve_date)
from rent_coordinator.extraction_prompt import PROMPT_VERSION, SYSTEM, render_thread
from rent_coordinator.queues import daily_list, manual_queues
from rent_coordinator.store import Actor, Store, WriteRefused
from rent_coordinator.workbench import review_candidate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from thread_corpus import THREADS  # noqa: E402

AS_OF = date(2026, 11, 30)
KEY = load_answer_key(DATA / "answer_key_threads.csv")
MODEL = "fake-model"
EXPECTED = len([r for r in KEY if r["type"] != "NONE"])     # 62 candidates on 40 threads


# --------------------------------------------------------------------------- fake clients

class KeyReplay:
    """A 'perfect model': answers each thread with its hand-written labels, expressed the way the
    prompt asks (weekday, day of month, half the rent...). Scoring its output must give 100%."""

    provider, model = "fake", MODEL

    def __init__(self, fail_after: int | None = None, edit=None):
        self.calls, self.fail_after, self.edit = 0, fail_after, edit
        corpus = {t["id"]: t for t in THREADS}
        self.by_msg, self.answers = {}, {}
        for tid in {r["thread_id"] for r in KEY}:
            rows = [r for r in KEY if r["thread_id"] == tid and r["type"] != "NONE"]
            labels = corpus[tid]["labels"]
            assert len(rows) == len(labels)
            self.answers[tid] = [self._answer(lab, row) for lab, row in zip(labels, rows)]
            for r in rows:
                for m in r["message_ids"]:
                    self.by_msg[m] = tid

    @staticmethod
    def _answer(label: dict, row: dict) -> dict:
        a = label.get("amount")
        amount = (None if row["amount"] is None else {"kind": "full_rent"} if a == "rent" else
                  {"kind": "half_rent"} if a == "half" else {"kind": "number", "value": row["amount"]})
        d = label.get("date")
        kind, _, arg = (d or "").partition(":")
        when = (None if d is None else {"kind": "weekday", "value": arg} if kind == "next" else
                {"kind": "day_of_month", "value": int(arg)} if kind == "day" else
                {"kind": "days_after", "value": int(arg)})
        return {"type": row["type"], "message_ids": row["message_ids"], "amount": amount, "date": when,
                "note": label.get("note"), "evidence": "..."}

    def complete_json(self, system, user, schema):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise llm.LLMUnavailable("service went down")
        ids = re.findall(r"\[(SMS\d+)\]", user)
        tid = next((self.by_msg[i] for i in ids if i in self.by_msg), None)
        data = {"candidates": [dict(c) for c in self.answers.get(tid, [])]}
        if self.edit:
            data = self.edit(tid, data)
        return llm.LLMResult(data=data, provider=self.provider, model=self.model, input_tokens=100, output_tokens=20)


class Down:
    provider, model = "fake", MODEL

    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, schema):
        self.calls += 1
        raise llm.LLMUnavailable("connection refused")


def gate_on(*langs, model=MODEL, prompt=PROMPT_VERSION) -> Gate:
    g = Gate()
    for lang in langs:
        g.set(model, prompt, lang, {"enabled": True})
    return g


@pytest.fixture
def nov():
    s = Store(clock=lambda: datetime(2026, 11, 30, 9, 0))
    load_november(s, as_of=AS_OF)
    return s


def genai(store):
    return [c for c in store.all("candidate") if c.body.get("source") == "genai"]


# --------------------------------------------------------------------------- the pipeline end to end

def test_perfect_model_scores_100_percent_in_both_languages(nov):
    """Date and amount resolution, the format check and the scorer agree with the hand labels."""
    report = extract_pending(nov, KeyReplay(), enforce_gate=False)
    assert report.outage is None and not report.refused
    assert len(report.cases_sent) == 38            # 40 threads; 2 hold only owner messages and are not sent
    s = score(genai_predictions(nov, KEY), KEY)
    for lang in ("en", "es"):
        fp = s["languages"][lang]["firm_promise"]
        assert (fp["precision"], fp["recall"]) == (1.0, 1.0), lang
        assert s["languages"][lang]["meets_nfr08"]
        for t, v in s["languages"][lang]["by_type"].items():
            assert v["correct"] == v["expected"] == v["proposed"], (lang, t)
    assert not s["wrong"] and not s["misses"]


def test_candidates_are_candidate_status_with_source_model_and_prompt(nov):
    """C2, C6, C7/NFR-09: Candidate status only; linked to messages; model and prompt recorded."""
    extract_pending(nov, KeyReplay(), enforce_gate=False)
    cands = genai(nov)
    assert len(cands) == EXPECTED == 62
    for c in cands:
        assert c.status == "Candidate"
        assert c.body["message_ids"] and all(nov.get("message", m) for m in c.body["message_ids"])
        assert c.body["model"] == MODEL and c.body["prompt_version"] == PROMPT_VERSION
    assert all(e["actor"] == "E6" for e in nov.audit("candidate") if e["outcome"] == "Accepted")


def test_messages_marked_extracted_and_a_second_run_sends_nothing(nov):
    fake = KeyReplay()
    extract_pending(nov, fake, enforce_gate=False)
    calls = fake.calls
    report = extract_pending(nov, fake, enforce_gate=False)
    assert fake.calls == calls and report.cases_sent == []
    assert len(genai(nov)) == EXPECTED                               # no duplicates
    assert "texts_to_review" not in manual_queues(nov)


def test_unconfirmed_promise_changes_nothing_until_a_person_confirms(nov):
    """A GenAI candidate never moves a case by itself (C2, NFR-04)."""
    extract_pending(nov, KeyReplay(), enforce_gate=False, case_ids=["C-L066-2026-11"])   # EN01: $1,750 Friday
    CaseEngine(nov).run(date(2026, 11, 16))
    assert nov.get("case", "C-L066-2026-11").status == "Late"
    promise = next(c for c in genai(nov) if c.body["type"] == "firm promise")
    assert (promise.body["amount"], promise.body["date"]) == (1750, "2026-11-20")
    review_candidate(nov, REVIEWER, promise.rid, "confirm")
    CaseEngine(nov).run(date(2026, 11, 16))
    case = nov.get("case", "C-L066-2026-11")
    assert case.status == "Promised" and case.body["follow_up_date"] == "2026-11-20"


def test_e6_cannot_confirm_its_own_candidate(nov):
    extract_pending(nov, KeyReplay(), enforce_gate=False, case_ids=["C-L066-2026-11"])
    c = genai(nov)[0]
    with pytest.raises(WriteRefused) as e:
        nov.write(Actor("E6"), "candidate", c.rid, "Confirmed", c.body)
    assert e.value.control == "C2"


# --------------------------------------------------------------------------- format check (C7)

def _edit_thread(tid_target, fn):
    return lambda tid, data: fn(data) if tid == tid_target else data


@pytest.mark.parametrize("bad, why", [
    (lambda d: {"answer": "sure"}, "no candidate list"),
    (lambda d: {"candidates": [dict(d["candidates"][0], type="promise-ish")]}, "unknown type"),
    (lambda d: {"candidates": [dict(d["candidates"][0], message_ids=["SMS99999"])]}, "not in the thread"),
    (lambda d: {"candidates": [dict(d["candidates"][0], message_ids=[])]}, "no supporting message"),
    (lambda d: {"candidates": [dict(d["candidates"][0], date={"kind": "weekday", "value": "someday"})]}, "weekday"),
    (lambda d: {"candidates": [dict(d["candidates"][0], amount={"kind": "number", "value": -5})]}, "not positive"),
])
def test_reply_out_of_form_is_refused_whole_and_logged(nov, bad, why):
    fake = KeyReplay(edit=_edit_thread("EN01", bad))
    report = extract_pending(nov, fake, enforce_gate=False, case_ids=["C-L066-2026-11"])
    assert genai(nov) == []
    assert report.refused and why in report.refused[0][1]
    refusals = [e for e in nov.audit("candidate") if e["outcome"] == "Refused"]
    assert len(refusals) == 1 and refusals[0]["control"] == "C7"
    assert nov.get("message", "SMS00002").status == "Attached"     # still waiting for a person
    assert any(q["case_id"] == "C-L066-2026-11" for q in manual_queues(nov)["texts_to_review"])


def test_one_bad_thread_does_not_stop_the_others(nov):
    fake = KeyReplay(edit=_edit_thread("EN01", lambda d: {"candidates": "?"}))
    report = extract_pending(nov, fake, enforce_gate=False)
    assert len(report.refused) == 1 and len(report.cases_sent) == 38
    assert len(genai(nov)) == EXPECTED - 2                              # EN01's two candidates are missing


def test_firm_promise_without_a_date_is_kept_as_unclear(nov):
    fake = KeyReplay(edit=_edit_thread("EN01", lambda d: {"candidates": [dict(d["candidates"][0], date=None)]}))
    extract_pending(nov, fake, enforce_gate=False, case_ids=["C-L066-2026-11"])
    (c,) = genai(nov)
    assert c.body["type"] == "unclear promise" and c.body["amount"] == 1750 and "format_note" in c.body


def test_dates_are_resolved_by_code_from_the_message_day():
    wed = date(2026, 11, 4)
    assert resolve_date({"kind": "weekday", "value": "fri"}, wed) == date(2026, 11, 6)
    assert resolve_date({"kind": "weekday", "value": "Wednesday"}, wed) == date(2026, 11, 11)   # same day -> next week
    assert resolve_date({"kind": "day_of_month", "value": 25}, wed) == date(2026, 11, 25)
    assert resolve_date({"kind": "day_of_month", "value": 2}, wed) == date(2026, 12, 2)         # already passed
    assert resolve_date({"kind": "day_of_month", "value": 31}, wed) is None                     # no Nov 31
    assert resolve_date({"kind": "days_after", "value": 1}, wed) == date(2026, 11, 5)
    assert resolve_date({"kind": "day_of_month", "value": 5}, date(2026, 12, 20)) == date(2027, 1, 5)
    assert resolve_date(None, wed) is None
    with pytest.raises(FormatError):
        resolve_date({"kind": "next payday", "value": 1}, wed)


def test_amounts_are_resolved_by_code_from_the_rent():
    assert resolve_amount({"kind": "full_rent"}, 1650) == 1650
    assert resolve_amount({"kind": "half_rent"}, 1650) == 825
    assert resolve_amount({"kind": "number", "value": "600"}, 1650) == 600
    assert resolve_amount(None, 1650) is None
    with pytest.raises(FormatError):
        resolve_amount({"kind": "number", "value": "lots"}, 1650)


def test_candidate_citing_only_earlier_messages_is_skipped():
    days = {"M1": date(2026, 11, 2), "M2": date(2026, 11, 5)}
    item = {"type": "reason note", "message_ids": ["M1"], "amount": None, "date": None, "note": "x", "evidence": ""}
    assert check_reply({"candidates": [item]}, {"M1", "M2"}, {"M2"}, 1000, days) == []


def test_prompt_sends_no_phone_or_tenant_id(nov):
    """NFR-01: only the text, the day and the rent leave the system."""
    seen = []

    class Spy(KeyReplay):
        def complete_json(self, system, user, schema):
            seen.append(user)
            return super().complete_json(system, user, schema)

    extract_pending(nov, Spy(), enforce_gate=False)
    phones = {m.body.get("phone") for m in nov.all("message")} - {None}
    for user in seen:
        assert not any(p in user for p in phones)
        assert not re.search(r"\bT\d{3}\b", user) and "Harris" not in user


# --------------------------------------------------------------------------- gate (C8, NFR-10)

def test_without_an_evaluation_nothing_is_sent(nov):
    fake = KeyReplay()
    report = extract_pending(nov, fake, gate=Gate())
    assert fake.calls == 0 and len(report.gated_off) == 38 and genai(nov) == []
    assert len(manual_queues(nov)["texts_to_review"]) == 38


def test_gate_switches_on_one_language_only(nov):
    report = extract_pending(nov, KeyReplay(), gate=gate_on("en"))
    langs = {nov.get("lease", nov.get("case", c).body["lease_id"]).body["language"] for c in report.cases_sent}
    assert langs == {"en"}
    assert {lang for _, lang in report.gated_off} == {"es"}


def test_changed_prompt_or_model_needs_a_new_evaluation(nov):
    """NFR-10: a gate entry for another prompt version or model does not switch this one on."""
    fake = KeyReplay()
    extract_pending(nov, fake, gate=gate_on("en", "es", prompt="extract-v0"))
    extract_pending(nov, fake, gate=gate_on("en", "es", model="another-model"))
    assert fake.calls == 0


def test_gate_round_trips_through_its_file(tmp_path):
    g = gate_on("es")
    g.save(tmp_path / "gate.json")
    g2 = Gate.load(tmp_path / "gate.json")
    assert g2.allows("es", MODEL) and not g2.allows("en", MODEL)
    assert not Gate.load(tmp_path / "missing.json").allows("es", MODEL)


# --------------------------------------------------------------------------- scorer

def test_scorer_counts_a_wrong_date_against_precision_and_recall():
    exp = [{"thread_id": "T1", "language": "en", "type": "firm promise", "amount": 600.0, "date": "2026-11-25",
            "message_ids": ["M1"]}]
    wrong = [dict(exp[0], date="2026-11-26")]
    s = score(wrong, exp)["languages"]["en"]["firm_promise"]
    assert (s["precision"], s["recall"]) == (0.0, 0.0)
    s = score(exp + wrong, exp)["languages"]["en"]["firm_promise"]
    assert (s["precision"], s["recall"]) == (0.5, 1.0)


def test_nfr08_needs_both_thresholds():
    exp = [{"thread_id": f"T{i}", "language": "es", "type": "firm promise", "amount": 1.0, "date": "2026-11-01",
            "message_ids": []} for i in range(20)]
    s = score(exp[:17], exp)["languages"]["es"]             # precision 100%, recall 85%: passes
    assert s["meets_nfr08"]
    s = score(exp[:16], exp)["languages"]["es"]             # recall 80%: fails
    assert not s["meets_nfr08"]
    extra = [dict(exp[0], thread_id="T99")]
    s = score(exp + extra, exp)["languages"]["es"]          # precision 20/21 = 95.2%: passes
    assert s["meets_nfr08"]
    s = score(exp + extra + [dict(extra[0], thread_id="T98")], exp)["languages"]["es"]   # 20/22 = 90.9%: fails
    assert not s["meets_nfr08"]


# --------------------------------------------------------------------------- outage (NFR-16)

def test_outage_writes_nothing_and_the_daily_list_is_unchanged(nov):
    before = [(i.case_id, i.state, i.balance) for i in daily_list(nov, AS_OF)]
    down = Down()
    report = extract_pending(nov, down, enforce_gate=False)
    assert report.outage and down.calls == 1                  # stops at the first failure
    assert genai(nov) == [] and not nov.all("message", status="Extracted")
    CaseEngine(nov).run(AS_OF)
    assert [(i.case_id, i.state, i.balance) for i in daily_list(nov, AS_OF)] == before
    assert len(manual_queues(nov)["texts_to_review"]) == 38


def test_outage_part_way_keeps_what_was_done_and_leaves_the_rest_waiting(nov):
    report = extract_pending(nov, KeyReplay(fail_after=5), enforce_gate=False)
    assert report.outage and len(report.cases_sent) == 5
    assert {c.body["case_id"] for c in genai(nov)} <= set(report.cases_sent)
    assert len(manual_queues(nov)["texts_to_review"]) == 38 - 5
    rest = extract_pending(nov, KeyReplay(), enforce_gate=False)      # service back: picks up the rest
    assert len(rest.cases_sent) == 33 and len(genai(nov)) == EXPECTED


def test_no_key_means_outage_not_a_crash(nov, monkeypatch):
    monkeypatch.setattr(llm, "_load_dotenv", lambda: None)            # never read a real .env in tests
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    report = extract_pending(nov)
    assert report.outage and "ANTHROPIC_API_KEY" in report.outage and genai(nov) == []


# --------------------------------------------------------------------------- adapter

def test_provider_is_chosen_by_configuration(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "_load_dotenv", lambda: None)
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:7b")
    c = llm.from_env()
    assert isinstance(c, llm.OllamaClient) and c.model == "qwen2.5:7b"
    monkeypatch.setenv("LLM_PROVIDER", "carrier-pigeon")
    with pytest.raises(llm.LLMUnavailable):
        llm.from_env()
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    monkeypatch.setenv("LLM_RECORDING", str(tmp_path / "none.json"))
    with pytest.raises(llm.LLMUnavailable):
        llm.from_env()


def test_anthropic_client_reads_the_json_reply_and_maps_errors_to_outage():
    anthropic = pytest.importorskip("anthropic")
    c = llm.AnthropicClient(model="claude-haiku-5-5", api_key="test-key-not-real")
    reply = SimpleNamespace(model="claude-haiku-5-5", usage=SimpleNamespace(input_tokens=900, output_tokens=60),
                            content=[SimpleNamespace(type="text", text='{"candidates": []}')])
    c._client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: reply))
    r = c.complete_json(SYSTEM, "x", {})
    assert r.data == {"candidates": []} and (r.input_tokens, r.output_tokens) == (900, 60)

    def fail(**kw):
        err = anthropic.APITimeoutError.__new__(anthropic.APITimeoutError)   # built without an HTTP request
        Exception.__init__(err, "Request timed out.")
        raise err
    c._client = SimpleNamespace(messages=SimpleNamespace(create=fail))
    with pytest.raises(llm.LLMUnavailable):
        c.complete_json(SYSTEM, "x", {})


def test_recorded_client_replays_only_the_exact_request(tmp_path):
    user = render_thread(1000, [{"id": "M1", "day": "2026-11-02", "weekday": "Mon", "sender": "tenant", "text": "hi"}])
    path = tmp_path / "rec.json"
    path.write_text(json.dumps({"model": "m", "prompt_version": PROMPT_VERSION, "responses": {
        llm.request_key(SYSTEM, user): {"data": {"candidates": []}, "input_tokens": 5, "output_tokens": 1}}}))
    c = llm.RecordedClient(path)
    assert c.complete_json(SYSTEM, user, {}).data == {"candidates": []}
    with pytest.raises(llm.LLMUnavailable):
        c.complete_json(SYSTEM, user + " changed", {})


def test_only_e1_and_e6_reach_the_genai_service():
    """C7: no module other than E6 (extraction.py) and E1 (lease_extraction.py, B6) imports the adapter."""
    allowed = {"extraction.py", "lease_extraction.py", "llm.py"}
    offenders = []
    for path in list((ROOT / "src" / "rent_coordinator").glob("*.py")) + list((ROOT / "app").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path.name not in allowed and re.search(r"(from \.|rent_coordinator\.?)\s*(import\s+)?llm\b|import anthropic", text):
            offenders.append(path.name)
    assert offenders == []


# --------------------------------------------------------------------------- recorded real runs

RECORDINGS = sorted(p for p in (ROOT / "eval" / "recordings").glob("*.json") if "_lease-" not in p.name)


@pytest.mark.parametrize("path", RECORDINGS, ids=[p.stem for p in RECORDINGS])
def test_recorded_run_reproduces_its_saved_scores(path):
    """A real model run, replayed offline, gives the scores saved with it. Catches any change to
    resolution, the format check or scoring that would silently change a reported number."""
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec["prompt_version"] != PROMPT_VERSION:
        pytest.skip("recording is for an older prompt version")
    results = [json.loads(p.read_text(encoding="utf-8"))
               for p in (ROOT / "eval" / "results").glob(f"*_{rec['model']}_{rec['prompt_version']}.json")]
    if not results:
        pytest.skip("no saved result for this recording")
    saved = max(results, key=lambda r: r["run_at"])["scores"]           # the latest run made this recording
    s = Store(clock=lambda: datetime(2026, 11, 30, 9, 0))
    load_november(s, as_of=AS_OF)
    extract_pending(s, llm.RecordedClient(path), enforce_gate=False, case_ids=sorted({r["case_id"] for r in KEY}))
    now = score(genai_predictions(s, KEY), KEY)
    for lang in saved["languages"]:
        assert now["languages"][lang]["firm_promise"] == saved["languages"][lang]["firm_promise"]


def test_anthropic_client_passes_only_arguments_the_installed_sdk_accepts():
    """Found on the first live run (V-17): SDK 2.x has no `temperature`, but the fake in the test
    above accepted any argument, so the error only showed against the real API."""
    anthropic = pytest.importorskip("anthropic")
    import inspect
    from anthropic.resources.messages import Messages
    accepted = set(inspect.signature(Messages.create).parameters)
    seen = {}
    c = llm.AnthropicClient(model="claude-haiku-5-5", api_key="test-key-not-real")
    reply = SimpleNamespace(model="m", usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                            content=[SimpleNamespace(type="text", text='{"candidates": []}')])
    c._client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: seen.update(kw) or reply))
    c.complete_json(SYSTEM, "x", {})
    assert set(seen) <= accepted, set(seen) - accepted


def test_anthropic_request_does_not_force_a_tool_call():
    """Found on the Sonnet run (V-19): claude-sonnet-5-5 rejects tool_choice "tool" (400). The reply's
    form is now set by structured outputs (output_config json_schema), which both models accept."""
    pytest.importorskip("anthropic")
    seen = {}

    def create(**kw):
        if kw.get("tool_choice", {}).get("type") in ("tool", "any"):
            raise llm.LLMUnavailable("400 tool_choice: type \"tool\" and \"any\" are not supported for this model")
        seen.update(kw)
        return SimpleNamespace(model="claude-sonnet-5-5", usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                               content=[SimpleNamespace(type="text", text='{"candidates": []}')])
    c = llm.AnthropicClient(model="claude-sonnet-5-5", api_key="test-key-not-real")
    c._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    from rent_coordinator.extraction_prompt import SCHEMA
    r = c.complete_json(SYSTEM, "x", SCHEMA)
    assert r.data == {"candidates": []}
    assert seen["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert "tools" not in seen and "tool_choice" not in seen


def test_rescore_matches_saved_responses_to_threads_without_the_request(nov, tmp_path):
    """scripts/rescore.py scores a saved run against the current key with no API call (CH-27)."""
    from rescore import rescore
    fake, saved = KeyReplay(), {}

    class Rec(KeyReplay):
        def complete_json(self, system, user, schema):
            r = fake.complete_json(system, user, schema)
            saved[llm.request_key(system, user)] = {"data": r.data, "input_tokens": 10, "output_tokens": 2}
            return r
    s = Store(clock=lambda: datetime(2026, 11, 30, 9, 0))
    load_november(s, as_of=AS_OF)
    extract_pending(s, Rec(), enforce_gate=False)
    path = tmp_path / "rec.json"
    path.write_text(json.dumps({"model": "m", "prompt_version": "extract-v0", "responses": saved}))
    run = rescore(path, nov, KEY)
    for lang in ("en", "es"):
        fp = run["scores"]["languages"][lang]["firm_promise"]
        assert (fp["expected"], fp["precision"], fp["recall"]) == (11, 1.0, 1.0)
