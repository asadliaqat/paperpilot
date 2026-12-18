"""Shared, JSON-safe utilities, state, caching and Groq call management."""
from __future__ import annotations
import datetime as dt, hashlib, json, os, re, tempfile, time, unicodedata, zipfile
from pathlib import Path
from typing import Any
import requests
from config import SETTINGS

class AgentError(Exception): pass
class MissingSecretError(AgentError): pass
class BudgetExceeded(AgentError): pass
class DailyLimitReached(AgentError): pass
class JSONParseError(AgentError): pass
class SearchUnavailable(AgentError): pass
class NoSourcesFound(AgentError): pass
class StageError(AgentError): pass

_session = None
_last_call = 0.0
_client = None

def bind_session(session):
    global _session
    _session = session

def _settings(): return (_session or {}).get("settings") or SETTINGS

def get_secret(name):
    try:
        from google.colab import userdata
        value = userdata.get(name)
        if value: return value
    except Exception: pass
    value = os.getenv(name)
    if value: return value
    raise MissingSecretError(f"Missing {name}. In Colab, click the key icon, add {name}, and enable notebook access; locally set the {name} environment variable.")

def log(stage, message): print(f"[{stage}] {message}")
def warn(message):
    if _session is not None: _session.setdefault("warnings", []).append(str(message))
    print(f"Warning: {message}")
def stage_banner(name): log(name, "Starting")
class stage_timer:
    def __init__(self, name): self.name=name
    def __enter__(self): self.start=time.monotonic(); return self
    def __exit__(self, *_): log(self.name, f"finished in {time.monotonic()-self.start:.1f}s")

def _state_dir(): return Path(_settings().get("STATE_DIR", "agent_state"))
def save_state(session):
    folder=_state_dir()/str(session["session_id"]); folder.mkdir(parents=True,exist_ok=True)
    path=folder/"session.json"; tmp=path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(session,ensure_ascii=False,indent=2,default=str),encoding="utf-8"); os.replace(tmp,path); return str(path)
def load_state(session_id_or_path):
    p=Path(session_id_or_path)
    if p.is_dir(): p=p/"session.json"
    elif not p.exists(): p=_state_dir()/str(session_id_or_path)/"session.json"
    session=json.loads(p.read_text(encoding="utf-8"));bind_session(session);return session
def export_state(session_id=None, path=None):
    if session_id is None:
        if _session is None:raise AgentError("No active session to export.")
        session_id=_session["session_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+",str(session_id)):raise AgentError("Invalid session id.")
    folder=_state_dir()/str(session_id); out=Path(path or f"{session_id}.zip")
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for f in folder.rglob("*"):
            if f.is_file(): z.write(f,f.relative_to(folder.parent))
    try:
        from google.colab import files
        files.download(str(out))
    except Exception: pass
    return str(out)

def _cache_path(): return _state_dir()/"cache.json"
def clear_cache():
    try: _cache_path().unlink()
    except FileNotFoundError: pass
def _cache_key(model,system,user,temp,max_tokens,reasoning_effort=None,expect_json=False):
    raw=json.dumps([model,system,user,temp,max_tokens,reasoning_effort,expect_json],ensure_ascii=False,separators=(",",":"))
    return hashlib.sha256(raw.encode()).hexdigest()
def _cache_read(key):
    try: return json.loads(_cache_path().read_text(encoding="utf-8")).get(key)
    except Exception: return None
def _cache_write(key,value):
    p=_cache_path(); p.parent.mkdir(parents=True,exist_ok=True)
    try: data=json.loads(p.read_text(encoding="utf-8"))
    except Exception: data={}
    data[key]=value; tmp=p.with_suffix(".tmp"); tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8"); os.replace(tmp,p)

def check_budget(estimated_tokens):
    used=(_session or {}).get("token_usage",{}).get("total",0)
    if used+estimated_tokens>_settings()["DAILY_TOKEN_LIMIT"]: raise BudgetExceeded("This request would exceed today's token budget; state has been saved.")
def wait_for_slot():
    global _last_call
    delay=_settings()["MIN_SECONDS_BETWEEN_CALLS"]-(time.monotonic()-_last_call)
    if delay>0: time.sleep(delay)
    _last_call=time.monotonic()
def _usage(response, prompt, result):
    u=getattr(response,"usage",None); p=getattr(u,"prompt_tokens",None) if u else None; c=getattr(u,"completion_tokens",None) if u else None
    p=int(p if p is not None else (len(prompt)+3)//4); c=int(c if c is not None else (len(result)+3)//4)
    s=_session.setdefault("token_usage",{"prompt":0,"completion":0,"total":0,"calls":0}) if _session is not None else None
    if s is not None:
        s["prompt"]+=p;s["completion"]+=c;s["total"]+=p+c;s["calls"]+=1
        cfg=_settings()
        if s["total"]>=cfg["DAILY_TOKEN_LIMIT"]*cfg["TOKEN_WARN_FRACTION"]: warn("Token use is above the configured warning threshold for today's budget.")

def parse_json(text):
    if not isinstance(text,str): raise JSONParseError("Model returned no text.")
    s=re.sub(r"```(?:json)?", "", text, flags=re.I).replace("```", "").strip()
    starts=[i for i in (s.find("{"),s.find("[")) if i>=0]
    if not starts: raise JSONParseError("No JSON object or list was returned.")
    start=min(starts); opener=s[start]; closer="}" if opener=="{" else "]"
    end=s.rfind(closer)
    if end<start: raise JSONParseError("Incomplete JSON response.")
    s=s[start:end+1]
    try:return json.loads(s)
    except json.JSONDecodeError:
        try:return json.loads(re.sub(r",\s*([}\]])",r"\1",s))
        except Exception as e: raise JSONParseError("Could not parse model JSON.") from e

def _is_transient_model_error(error):
    """Recognize temporary transport failures that are safe to retry."""
    names={cls.__name__.lower() for cls in type(error).__mro__}
    if isinstance(error,(TimeoutError,ConnectionError,OSError)):
        return True
    if names & {"apiconnectionerror","apitimeouterror","connecterror","connecttimeout","readtimeout","writetimeout","pooltimeout","timeoutexception"}:
        return True
    message=str(error).lower()
    return any(term in message for term in ("connection error","connection reset","timed out","timeout","temporary failure","network is unreachable"))

def ask_llm(task, system, user, model="strong", max_tokens=1000, temperature=0, expect_json=False, _repair=True):
    global _client
    cfg=_settings();model_name=cfg["MODEL_STRONG"] if model=="strong" else cfg["MODEL_FAST"] if model=="fast" else model
    effort=cfg.get("GROQ_REASONING_EFFORT","low") if model_name.startswith("openai/gpt-oss-") else None
    key=_cache_key(model_name,system,user,temperature,max_tokens,effort,expect_json)
    if cfg["USE_CACHE"]:
        cached=_cache_read(key)
        if cached is not None: log(task,"cache hit"); return cached
    check_budget((len(system)+len(user)+max_tokens)//4)
    api_key=get_secret("GROQ_API_KEY")
    if _client is None:
        from groq import Groq
        _client=Groq(api_key=api_key)
    models=[model_name, cfg["MODEL_FAST"] if model_name==cfg["MODEL_STRONG"] else cfg["MODEL_STRONG"]]
    last=None; raw=""
    for m in models:
        for attempt in range(cfg["MAX_RETRIES"]):
            wait_for_slot()
            try:
                request={"model":m,"messages":[{"role":"system","content":system},{"role":"user","content":user}],"temperature":temperature,"max_completion_tokens":max_tokens}
                # GPT-OSS spends part of max_completion_tokens on reasoning. Keep
                # JSON-oriented pipeline calls from exhausting their output budget.
                if m.startswith("openai/gpt-oss-"):
                    request["reasoning_effort"]=cfg.get("GROQ_REASONING_EFFORT","low")
                    if expect_json:request["response_format"]={"type":"json_object"}
                resp=_client.chat.completions.create(**request)
                choice=resp.choices[0];message=choice.message
                raw=(getattr(message,"content",None) or "").strip()
                _usage(resp,system+user,raw)
                if not raw:
                    reason=getattr(message,"refusal",None)
                    finish=getattr(choice,"finish_reason",None)
                    last=AgentError(f"Model returned empty content (finish_reason={finish or 'unknown'}{'; refusal='+str(reason)[:160] if reason else ''}).")
                    if attempt<cfg["MAX_RETRIES"]-1:
                        delay=cfg["RETRY_START_SECONDS"]*(2**attempt)
                        log(task,f"{m} returned empty content (finish_reason={finish or 'unknown'}); retrying in {delay}s")
                        time.sleep(delay)
                    continue
                parsed=parse_json(raw) if expect_json else raw
                if cfg["USE_CACHE"]: _cache_write(key,parsed)
                return parsed
            except Exception as e:
                last=e; status=getattr(e,"status_code",None); msg=str(e).lower()
                if "daily" in msg and "token" in msg:
                    if _session: save_state(_session)
                    raise DailyLimitReached("Groq's daily token limit was reached. State is saved; wait for the reset.") from e
                if status in (400,401,403): raise
                if isinstance(e,JSONParseError):break
                if isinstance(e,AgentError):break
                transient=status in (429,500,502,503,504) or _is_transient_model_error(e)
                if not transient:raise
                if attempt<cfg["MAX_RETRIES"]-1:
                    delay=cfg["RETRY_START_SECONDS"]*(2**attempt)
                    log(task,f"{m} temporary connection/service error; retrying in {delay}s")
                    time.sleep(delay)
        log(task,f"{m} failed: {str(last)[:240]}; trying fallback model")
    if expect_json and _repair and raw:
        try:
            repaired=ask_llm(task+" JSON repair",system+" Return valid JSON only and follow this schema exactly; do not add facts.",f"Original request:\n{user}\n\nExpected schema/instructions:\n{system}\n\nBroken response:\n{raw}",model="fast",max_tokens=max_tokens,temperature=0,expect_json=True,_repair=False)
            return repaired
        except Exception: pass
    raise StageError(f"{task} failed after retries: {last}") from last

def normalize(text):
    s=unicodedata.normalize("NFKC",str(text or "")).lower().replace("\u00ad","")
    s=s.translate(str.maketrans({"“":"\"","”":"\"","‘":"'","’":"'","–":"-","—":"-"}))
    s=re.sub(r"-\s*\n\s*", "", s); return re.sub(r"\s+"," ",s).strip()
def split_sentences(text):
    s=re.sub(r"\b(et al|Fig|i\.e|e\.g|vs|Dr|Mr|Mrs|Prof)\.",lambda m:m.group(0).replace(".","<DOT>"),str(text or ""),flags=re.I)
    s=re.sub(r"(?<=\d)\.(?=\d)","<DOT>",s)
    s=re.sub(r"\b([A-Z])\.(?=\s+[A-Z])",r"\1<DOT>",s)
    return [x.replace("<DOT>",".").strip() for x in re.split(r"(?<=[.!?])\s+",s) if x.strip()]
_NUM_RE=re.compile(r"(?<![\w])\d[\d,]*(?:\.\d+)?\s*%?|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b",re.I)
_WORDS={w:str(i) for i,w in enumerate("zero one two three four five six seven eight nine ten".split())}
def extract_numbers(text):
    out=[]
    for m in _NUM_RE.finditer(str(text or "")):
        x=m.group().strip().lower(); x=_WORDS.get(x,x.replace(",","").replace("%","").strip())
        if x not in out: out.append(x)
    return out
def word_count(text): return len(re.findall(r"\b[\w'-]+\b",str(text or "")))
def truncate_at_sentence(text,max_chars):
    text=str(text or "")
    if len(text)<=max_chars:return text
    part=text[:max_chars]; ends=[part.rfind(x) for x in ".!?\n"]; i=max(ends)
    return part[:i+1].strip() if i>0 else part.rstrip()
_STOP=set("a an and are as at be by for from has have in into is it of on or that the their this to was were with how what where who why".split())
def key_terms(topic):
    words=re.findall(r"[a-z0-9]+",normalize(topic)); return [re.sub(r"(ing|ed|es|s)$","",w) for w in words if w not in _STOP and len(w)>2 and not w.isdigit()]
def title_key(title): return re.sub(r"[^a-z0-9]","",normalize(title))
def new_id(prefix,n): return f"{prefix}{int(n):03d}"
def normalize_doi(value):
    if not value:return None
    s=str(value).strip().lower(); s=re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)","",s)
    return s if re.fullmatch(r"10\.\d{4,9}/\S+",s) else None
def http_get_json(url,params=None,headers=None):
    h={"User-Agent":f"AIResearchPaperAgent/1.0 ({_settings().get('CONTACT_EMAIL') or 'contact unavailable'})"}; h.update(headers or {})
    last_error=None
    for attempt in range(3):
        try:
            r=requests.get(url,params=params,headers=h,timeout=20)
        except requests.RequestException as exc:
            last_error=exc
            if attempt<2:
                time.sleep(min(4,2**attempt))
                continue
            raise requests.RequestException(f"Request retries exhausted ({type(exc).__name__}).") from None
        if r.status_code==429 or r.status_code>=500:
            if attempt<2:
                ra=r.headers.get("Retry-After")
                try:delay=float(ra) if ra else 2**attempt
                except (TypeError,ValueError):
                    try:
                        import email.utils
                        delay=max(0,(email.utils.parsedate_to_datetime(ra)-dt.datetime.now(dt.timezone.utc)).total_seconds())
                    except Exception:delay=2**attempt
                time.sleep(min(4,max(0,delay))); continue
            raise requests.RequestException(f"Request retries exhausted (HTTP {r.status_code}).")
        r.raise_for_status(); return r.json()
    raise requests.RequestException(f"Request retries exhausted ({type(last_error).__name__ if last_error else 'transient provider error'}).")
