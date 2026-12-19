"""Evidence-first research pipeline: discovery through paper assembly.

Every public stage consumes and returns ordinary dictionaries/lists so sessions
can be saved as JSON. LLM output is never trusted without deterministic checks.
"""
from __future__ import annotations
import datetime as dt, difflib, json, re, time, uuid
import copy
from collections import Counter
from pathlib import Path
from modules.core import *
from modules import core
from config import SETTINGS

STAGES=["search","relevance","select","extract","gate","claims","validate","outline","write","check","cite","assemble","report"]

def create_session(topic, settings=None):
    now=dt.datetime.now(dt.timezone.utc).isoformat()
    s={"session_id":dt.datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:4],"created_at":now,"topic":topic,"settings":dict(settings or SETTINGS),"stage_status":{x:"pending" for x in STAGES},"sources":[],"claims":[],"outline":None,"paper":None,"versions":{},"chat_history":[],"edit_log":[],"edit_records":[],"token_usage":{"prompt":0,"completion":0,"total":0,"calls":0},"warnings":[],"report":None,"elapsed_seconds":0}
    core.bind_session(s); save_state(s)
    try:
        p=Path(s["settings"]["STATE_DIR"])/"last_session.json";p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps({"session_id":s["session_id"],"topic":topic}),encoding="utf-8")
    except Exception:pass
    return s

def list_sessions(state_dir=None):
    base=Path(state_dir or SETTINGS["STATE_DIR"]);items=[]
    if not base.exists():return items
    for path in base.glob("*/session.json"):
        try:
            data=json.loads(path.read_text(encoding="utf-8"));items.append({"session_id":data.get("session_id"),"topic":data.get("topic"),"created_at":data.get("created_at"),"stage_status":data.get("stage_status"),"path":str(path)})
        except Exception:continue
    return sorted(items,key=lambda x:x.get("created_at") or "",reverse=True)

def delete_session(session_id,state_dir=None):
    import shutil
    if not re.fullmatch(r"[A-Za-z0-9_-]+",str(session_id)):return False
    base=Path(state_dir or SETTINGS["STATE_DIR"]);folder=base/str(session_id)
    if not folder.exists() or folder.resolve().parent!=base.resolve():return False
    shutil.rmtree(folder);return True

def append_message(session,role,content,intent=None,result=None):
    session.setdefault("chat_history",[]).append({"role":role,"content":content,"timestamp":dt.datetime.now(dt.timezone.utc).isoformat(),"intent":intent,"result":result})
    save_state(session)
def build_context(session,section_ids=None):
    p=session.get("paper") or {}; ids=set(section_ids or [])
    sections=[x for x in p.get("sections",[]) if not ids or x.get("section_id") in ids]
    return {"topic":session.get("topic"),"headings":[x.get("heading") for x in p.get("sections",[])],"sections":sections,"claims":[c for c in session.get("claims",[]) if c.get("validation",{}).get("verdict")=="supported"],"chat_history":session.get("chat_history",[])[-SETTINGS["CHAT_CONTEXT_MESSAGES"]:],"edit_log":session.get("edit_log",[])[-SETTINGS["EDIT_LOG_LINES"]:]}

def validate_topic(topic):
    topic=re.sub(r"\s+"," ",str(topic or "")).strip()
    if len(topic)<10 or len(topic.split())<3:return None,"too vague: say what, where or who"
    if len(topic)>300: warn("Topic was truncated to 300 characters."); topic=topic[:300]
    latin=sum(ch.isascii() and ch.isalpha() for ch in topic); alpha=sum(ch.isalpha() for ch in topic)
    if alpha and latin/alpha<.5: warn("The topic appears mostly non-English; version 1 searches English sources.")
    return topic,None

def expand_queries(topic,settings=None):
    settings=settings or SETTINGS
    if not settings.get("USE_QUERY_EXPANSION",True):return [topic]
    try:
        x=ask_llm("Query expansion","Return JSON only: {\"queries\":[string]}. Provide up to two concise alternative academic search phrasings. No new factual assumptions.",f"Topic: {topic}","fast",250,0,True)
        qs=x.get("queries",[]) if isinstance(x,dict) else []
        return list(dict.fromkeys([topic]+[" ".join(str(q).split()[:8]) for q in qs if str(q).strip()]))[:3]
    except Exception as e: warn(f"Query expansion skipped: {e}"); return [topic]

def _abstract(idx):
    if not idx:return ""
    try:
        words=[""]*(max(max(v) for v in idx.values())+1)
        for w,ps in idx.items():
            for p in ps: words[p]=w
        return " ".join(words).strip()
    except Exception:return ""
def _oa_source(w):
    loc=w.get("primary_location") or {}; venue=((loc.get("source") or {}).get("display_name") or "")
    typ=(w.get("type") or "").lower(); vtype=((loc.get("source") or {}).get("type") or "").lower()
    repository_venue=bool(re.search(r"\b(zenodo|arxiv|ssrn|biorxiv|medrxiv|osf|figshare|research square)\b",venue,re.I))
    if "book" in typ: st="book"
    elif "preprint" in typ or "repository" in vtype or repository_venue:st="preprint"
    elif "proceed" in typ or "proceed" in venue.lower() or "conference" in vtype: st="conference"
    elif vtype=="journal" and venue: st="journal"
    else:st="unknown"
    b=w.get("biblio") or {}; oa=w.get("open_access") or {}; authors=[(x.get("author") or {}).get("display_name") for x in w.get("authorships",[]) if (x.get("author") or {}).get("display_name")]
    doi=normalize_doi(w.get("doi"));
    return {"provider":"openalex","provider_id":w.get("id"),"provider_ids":{"openalex":w.get("id")},"title":w.get("display_name") or "","authors":authors,"year":w.get("publication_year"),"venue":venue,"volume":b.get("volume") or "","issue":b.get("issue") or "","pages":"-".join(str(x) for x in [b.get("first_page"),b.get("last_page")] if x),"article_number":b.get("article_number") or "","doi":doi,"url":loc.get("landing_page_url") or w.get("id") or "","oa_url":oa.get("oa_url") or "","source_type":st,"raw_type":typ,"publication_types":[],"is_survey":bool(re.search(r"survey|review|meta-analysis",w.get("display_name") or "",re.I)),"is_retracted":bool(w.get("is_retracted")),"language":w.get("language"),"cited_by_count":w.get("cited_by_count"),"abstract":_abstract(w.get("abstract_inverted_index")),"text":"","text_kind":"none","text_chars":0,"text_url":"","summary":"","relevance":{"score":None,"reason":""},"credibility":{},"status":"candidate","reject_reason":""}
def _ss_source(p):
    pub=(p.get("publicationVenue") or {}).get("name") or p.get("venue") or ""; pt=p.get("publicationTypes") or []
    is_repository=bool(re.search(r"\b(zenodo|arxiv|ssrn|biorxiv|medrxiv|osf|figshare|research square)\b",pub,re.I))
    st="conference" if any("conference" in x.lower() for x in pt) or "conference" in pub.lower() else "journal" if "JournalArticle" in pt else "book" if "book" in [x.lower() for x in pt] else "preprint" if is_repository or any("preprint" in x.lower() for x in pt) else "unknown"
    doi=normalize_doi((p.get("externalIds") or {}).get("DOI")); pdf=(p.get("openAccessPdf") or {}).get("url")
    return {"provider":"semantic_scholar","provider_id":p.get("paperId"),"provider_ids":{"semantic_scholar":p.get("paperId")},"title":p.get("title") or "","authors":[a.get("name") for a in p.get("authors",[]) if a.get("name")],"year":p.get("year"),"venue":pub,"volume":"","issue":"","pages":"","article_number":"","doi":doi,"url":p.get("url") or pdf or "","oa_url":pdf or "","source_type":st,"raw_type":"","publication_types":pt,"is_survey":bool(re.search(r"survey|review|meta-analysis",p.get("title") or "",re.I)),"is_retracted":False,"language":None,"cited_by_count":p.get("citationCount"),"abstract":p.get("abstract") or "","text":"","text_kind":"none","text_chars":0,"text_url":"","summary":"","relevance":{"score":None,"reason":""},"credibility":{},"status":"candidate","reject_reason":""}

def _merge_sources(items):
    merged=[]
    for s in items:
        match=None
        for m in merged:
            same_doi=s.get("doi") and s["doi"]==m.get("doi")
            years=s.get("year") and m.get("year") and abs(int(s["year"])-int(m["year"]))<=1
            ratio=difflib.SequenceMatcher(None,title_key(s.get("title")),title_key(m.get("title"))).ratio()*100
            if same_doi or (years and title_key(s.get("title"))==title_key(m.get("title"))) or ratio>=95:match=m;break
        if match is None:merged.append(s);continue
        for k,v in s.items():
            if k=="provider_ids":match[k].update(v)
            elif k=="cited_by_count" and v is not None:match[k]=max(match.get(k) or 0,v)
            elif k=="abstract" and len(v or "")>len(match.get(k) or ""):match[k]=v
            elif not match.get(k) and v:match[k]=v
    return merged

def search_sources(topic,settings=None):
    settings=settings or SETTINGS; topic,err=validate_topic(topic)
    if err:raise ValueError(err)
    queries=expand_queries(topic,settings); all_items=[]; errors=[]; counts={"openalex":0,"semantic_scholar":0}
    for q in queries:
        try:
            params={"search":q,"per_page":settings["POOL_PER_PROVIDER"],"select":"id,doi,display_name,publication_year,type,primary_location,biblio,cited_by_count,is_retracted,language,authorships,open_access,abstract_inverted_index","mailto":settings.get("CONTACT_EMAIL") or None}
            filters=[]
            if settings.get("YEAR_MIN"):filters.append(f"from_publication_date:{settings['YEAR_MIN']}-01-01")
            if settings.get("YEAR_MAX"):filters.append(f"to_publication_date:{settings['YEAR_MAX']}-12-31")
            if filters:params["filter"]=",".join(filters)
            data=http_get_json("https://api.openalex.org/works",params)
            rows=data.get("results",[]);rows.sort(key=lambda x:bool(x.get("abstract_inverted_index")),reverse=True);counts["openalex"]+=len(rows); all_items += [_oa_source(x) for x in rows]
        except Exception as e: errors.append(f"OpenAlex ({type(e).__name__})")
        try:
            params={"query":q,"limit":settings["POOL_PER_PROVIDER"],"fields":"title,abstract,authors,year,venue,publicationVenue,journal,citationCount,externalIds,openAccessPdf,publicationTypes,url"}
            if settings.get("YEAR_MIN"):params["year"]=(str(settings["YEAR_MIN"])+"-"+(str(settings.get("YEAR_MAX") or dt.date.today().year)))
            headers={"x-api-key":settings["S2_API_KEY"]} if settings.get("S2_API_KEY") else {}
            data=http_get_json("https://api.semanticscholar.org/graph/v1/paper/search",params,headers)
            rows=data.get("data",[]);rows.sort(key=lambda x:bool(x.get("abstract")),reverse=True);counts["semantic_scholar"]+=len(rows); all_items += [_ss_source(x) for x in rows]
        except Exception as e: errors.append(f"Semantic Scholar ({type(e).__name__})")
    if len(errors)>=2*len(queries):raise SearchUnavailable("Both academic search providers failed; check your connection and retry.")
    if errors:
        log("search", "Provider failures: "+", ".join(errors[:6]))
        warn("Some academic search indexes were unavailable; results from available indexes were used.")
    merged=_merge_sources(all_items); rejected=Counter()
    for s in merged:
        reason=""
        title=s.get("title",""); year=s.get("year"); lang=s.get("language")
        if not title:reason="MISSING_TITLE"
        elif s.get("is_retracted"):reason="RETRACTED"
        elif re.match(r"\s*(erratum|correction|retraction)\b",title,re.I):reason="ERRATUM_OR_CORRECTION"
        elif year and settings.get("YEAR_MIN") and year<settings["YEAR_MIN"]:reason="YEAR_OUT_OF_RANGE"
        elif year and settings.get("YEAR_MAX") and year>settings["YEAR_MAX"]:reason="YEAR_OUT_OF_RANGE"
        elif lang and lang not in settings.get("ALLOWED_LANGUAGES",["en"]):reason="NON_ENGLISH"
        elif s.get("raw_type","").lower() in {"editorial","erratum","letter","paratext","peer-review"} or any(str(x).lower() in {"editorial","lettersandcomments"} for x in s.get("publication_types",[])):reason="EXCLUDED_PUBLICATION_TYPE"
        elif any(v.lower() in (s.get("venue") or "").lower() for v in settings.get("VENUE_BLOCKLIST",[])):reason="BLOCKLIST_VENUE"
        if reason:s["status"]="rejected";s["reject_reason"]=reason;rejected[reason]+=1
    valid=[s for s in merged if s["status"]=="candidate"]
    if not valid:raise NoSourcesFound("No academic sources found. Broaden the wording or remove the year filter.")
    for i,s in enumerate(merged,1):s["source_id"]=new_id("S",i)
    log("search",f"OpenAlex {counts['openalex']}; Semantic Scholar {counts['semantic_scholar']}; merged {len(merged)}; rejected {dict(rejected)}")
    return merged

def filter_relevance(topic,candidates,settings=None):
    settings=settings or SETTINGS; terms=key_terms(topic); pre=[];hard_rejected=[s for s in candidates if s.get("status")!="candidate"]
    for s in candidates:
        if s.get("status")!="candidate":continue
        hay=normalize((s.get("title") or "")+" "+(s.get("abstract") or ""))
        if not any(t in hay for t in terms):s["status"]="rejected";s["reject_reason"]="OFF_TOPIC_RULE"
        else:pre.append(s)
    for start in range(0,len(pre),10):
        batch=pre[start:start+10]
        try:
            payload=[{"source_id":s["source_id"],"title":s["title"],"abstract":(s.get("abstract") or "")[:400]} for s in batch]
            out=ask_llm("Relevance filter","Rate title and abstract only; use no outside knowledge. Answer 1 when unsure; no abstract means at most 2. Return JSON {\"scores\":[{\"source_id\":str,\"score\":0-3,\"reason\":str}]}.",json.dumps({"topic":topic,"sources":payload}),"fast",600,0,True)
            by={x.get("source_id"):x for x in out.get("scores",[])}
            for s in batch:
                x=by.get(s["source_id"],{}); score=max(0,min(3,int(x.get("score",1))))
                if not s.get("abstract"):score=min(score,2)
                s["relevance"]={"score":score,"reason":str(x.get("reason","uncertain"))[:120]}
        except Exception as e:
            warn(f"Relevance model failed; conservative fallback used: {e}")
            for s in batch:s["relevance"]={"score":1 if s.get("abstract") else 1,"reason":"model unavailable; uncertain"}
    threshold=settings.get("RELEVANCE_MIN",2); kept=[s for s in pre if (s.get("relevance",{}).get("score") or 0)>=threshold]
    if len(kept)<settings["SOURCES_MIN"] and threshold>1:
        threshold=1; kept=[s for s in pre if (s.get("relevance",{}).get("score") or 0)>=threshold];warn("Relevance threshold relaxed to 1 to retain possible sources.")
    for s in pre:
        if s not in kept:s["status"]="rejected";s["reject_reason"]="NOT_RELEVANT"
    log("relevance",f"Kept {len(kept)} of {len(pre)} eligible candidates");return hard_rejected+kept

def score_credibility(source,current_year=None,settings=None):
    settings=settings or SETTINGS; now=current_year or dt.date.today().year; typ=source.get("source_type")
    pts={"source_type":{"journal":30,"conference":26,"book":20,"preprint":10,"web":3,"unknown":5}.get(typ,5)}
    age=max(0,now-(source.get("year") or now)); cites=source.get("cited_by_count")
    rate=(cites/max(1,age+1)) if cites is not None else None
    impact=(25 if rate>=50 else 18 if rate>=10 else 12 if rate>=3 else 6 if rate>=1 else 1) if rate is not None else 3
    pts["citation_impact"]=impact;pts["named_venue"]=6 if source.get("venue") else 0;pts["doi"]=6 if source.get("doi") else 0
    pts["recency"]=8 if age<=3 else 5 if age<=7 else 3 if age<=12 else 1
    pts["completeness"]=(3 if source.get("authors") else 0)+(2 if source.get("year") else 0)+(2 if len(source.get("abstract") or "")>=settings["MIN_TEXT_CHARS"] else 0)
    total=sum(pts.values());return {"score":total,"tier":"high" if total>=65 else "medium" if total>=40 else "low","breakdown":pts}

def select_sources(candidates,settings=None):
    settings=settings or SETTINGS
    candidates=[s for s in candidates if s.get("status")=="candidate"]
    for s in candidates:
        s["credibility"]=score_credibility(s,settings=settings); rel=s.get("relevance",{}).get("score") or 0
        s["rank_score"]=.6*s["credibility"]["score"]+.4*rel/3*100
    ordered=sorted(candidates,key=lambda s:(s["rank_score"],s.get("cited_by_count") or 0),reverse=True); chosen=[];pre=low=0
    maxpre=int(settings["SOURCES_TARGET"]*settings["MAX_PREPRINT_SHARE"])
    for s in ordered:
        if len(chosen)>=settings["SOURCES_TARGET"]:break
        if s["source_type"]=="preprint" and pre>=maxpre:continue
        if s["credibility"]["tier"]=="low" and low>=2:continue
        s["status"]="selected";chosen.append(s);pre+=s["source_type"]=="preprint";low+=s["credibility"]["tier"]=="low"
    if len(chosen)<settings["SOURCES_TARGET"]:
        for s in ordered:
            if len(chosen)>=settings["SOURCES_TARGET"]:break
            if s in chosen or (s["credibility"]["tier"]=="low" and low>=2):continue
            s["status"]="selected";chosen.append(s);low+=s["credibility"]["tier"]=="low"
    for s in ordered:
        if s not in chosen and s["status"]=="candidate":s["status"]="reserve"
    log("select",f"Selected {len(chosen)} sources; reserves {sum(s['status']=='reserve' for s in ordered)}")
    return chosen,[s for s in ordered if s["status"]=="reserve"]

def _clean_text(text):
    t=re.sub(r"(?<=\w)-\s*\n\s*(?=\w)","",str(text or ""))
    t=re.sub(r"(?im)^\s*(references|bibliography)\s*$", "\n__REFS__",t)
    mark=t.find("__REFS__",int(len(t)*.6))
    if mark>=0:t=t[:mark]
    lines=t.splitlines();counts=Counter(x.strip() for x in lines if x.strip());lines=[x for x in lines if not (x.strip() and counts[x.strip()]>=3) and not re.fullmatch(r"\s*\d+\s*",x)]
    t=" ".join(lines);return re.sub(r"\s+"," ",t).strip()
def _fetch_url(url):
    if not url:return ""
    r=requests.get(url,timeout=20,headers={"User-Agent":"Mozilla/5.0 (compatible; ResearchPaperAgent/1.0)"},stream=True)
    r.raise_for_status(); chunks=[];size=0
    for b in r.iter_content(65536):
        size+=len(b)
        if size>15*1024*1024:raise ValueError("download exceeds 15 MB")
        chunks.append(b)
    data=b"".join(chunks)
    if b"%PDF" in data[:1024]:
        import io
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data));return "\n".join((p.extract_text() or "") for p in reader.pages[:30])
    import trafilatura
    return trafilatura.extract(data.decode("utf-8",errors="replace"),include_comments=False,include_tables=False) or ""
def _passages(text,topic,max_chars):
    terms=key_terms(topic); paras=[p.strip() for p in re.split(r"\n\s*\n",text) if len(p.strip())>=200]
    doc=normalize(text); df={t:sum(t in normalize(p) for p in paras) for t in terms}
    scored=[]
    for i,p in enumerate(paras):
        n=normalize(p); score=sum(n.count(t)*(1+len(paras)/max(1,df[t])) for t in terms)
        if re.search(r"abstract|introduction|results|conclusion",p[:80],re.I):score+=2
        scored.append((score,i,p))
    chosen=[];size=0
    for _,i,p in sorted(scored,reverse=True):
        if size+len(p)>max_chars:continue
        chosen.append((i,p));size+=len(p)
    return "\n\n".join(p for _,p in sorted(chosen))
def extract_text(source,settings=None,topic=""):
    settings=settings or SETTINGS; abstract=source.get("abstract") or ""; mode=settings["FULL_TEXT_MODE"]
    if mode=="abstract_only" and abstract:
        if len(abstract)>=settings["MIN_TEXT_CHARS"]:return {"text":abstract[:settings["MAX_TEXT_CHARS"]],"text_kind":"abstract","text_url":""}
        return {"error":"TOO_SHORT"}
    usefull=mode=="deep" or (mode=="auto" and len(abstract)<600) or (mode=="abstract_only" and len(abstract)<settings["MIN_TEXT_CHARS"])
    if not usefull and len(abstract)>=settings["MIN_TEXT_CHARS"]:return {"text":abstract[:settings["MAX_TEXT_CHARS"]],"text_kind":"abstract","text_url":""}
    full=""
    for url in dict.fromkeys([source.get("oa_url"),source.get("url")]):
        if url:
            try:
                time.sleep(1);full=_clean_text(_fetch_url(url))
                if full:break
            except Exception as e:warn(f"Could not extract {source.get('source_id')}: {e}")
    if full:
        pay=re.search(r"subscribe to read|access denied|enable javascript|captcha",full,re.I)
        alpha=sum(c.isalpha() for c in full)/max(1,len(full)); stop_count=len(re.findall(r"\b(the|and|of|to|in|is|for|with|that|this)\b",full,re.I)); stop_ratio=stop_count/max(1,word_count(full))
        if pay:return {"error":"PAYWALL"}
        if len(full)<settings["MIN_TEXT_CHARS"]: return {"error":"TOO_SHORT"}
        if alpha<.6 or stop_ratio<.12:return {"error":"NOT_ENGLISH_OR_GARBLED"}
        use=_passages(full,topic,settings["MAX_TEXT_CHARS"]) if mode=="deep" else full[:settings["MAX_TEXT_CHARS"]]
        if abstract:use=abstract+"\n\n"+use
        return {"text":use[:settings["MAX_TEXT_CHARS"]],"text_kind":"full_text","text_url":source.get("oa_url") or source.get("url") or ""}
    if len(abstract)>=settings["MIN_TEXT_CHARS"]:return {"text":abstract[:settings["MAX_TEXT_CHARS"]],"text_kind":"abstract","text_url":""}
    return {"error":"NO_USABLE_TEXT"}
def extract_for_selected(selected,reserve,settings=None,topic=""):
    settings=settings or SETTINGS; reserve=list(reserve);out=[];replacements=0
    for source in list(selected):
        res=extract_text(source,settings,topic)
        while res.get("error") and reserve and replacements<2:
            source["status"]="rejected";source["reject_reason"]=res["error"];source=reserve.pop(0);replacements+=1;source["status"]="selected";res=extract_text(source,settings,topic)
        if res.get("error"):source["status"]="rejected";source["reject_reason"]=res["error"];continue
        source.update(res);source["text_chars"]=len(source["text"]);out.append(source)
    return out,reserve

def source_gate(selected,settings=None):
    settings=settings or SETTINGS;chars=sum(s.get("text_chars",0) for s in selected);n=len(selected)
    relevance_ok=sum((s.get("relevance",{}).get("score") or 0)>=settings["RELEVANCE_MIN"] for s in selected)
    credible=sum(s.get("credibility",{}).get("score",0)>=50 for s in selected)
    peer_review_proxy=sum(s.get("source_type") in {"journal","conference"} for s in selected)
    level="stop" if n<2 else "pass" if n>=settings["SOURCES_MIN"] and chars>=3000 and credible>=max(1,settings["SOURCES_MIN"]//2) and relevance_ok==n and peer_review_proxy>=max(2,settings["SOURCES_MIN"]//2) else "limited"
    rej=Counter(s.get("reject_reason") for s in (core._session or {}).get("sources",[]) if s.get("reject_reason"))
    msg=f"Found {len((core._session or {}).get('sources',[]))} sources; selected {n}; rejected {sum(rej.values())}; relevance-qualified {relevance_ok}; credible-score >= 50: {credible}; journal/conference records: {peer_review_proxy}. Top rejections: {dict(rej.most_common(3))}. Suggestions: broaden the wording, remove the year filter, try FULL_TEXT_MODE='deep', or use synonyms."
    return {"ok":level!="stop","level":level,"message":msg,"stats":{"sources":n,"characters":chars,"credible":credible,"relevance_qualified":relevance_ok,"journal_conference_records":peer_review_proxy}}

def _claim(prompt_task,source,topic,settings):
    system=("Extract only source-grounded claims. Return JSON {summary:string,claims:[{claim:string,evidence_quote:string,claim_type:string}]}. "+
      f"Each claim is one self-contained fact, <= {settings['CLAIM_MAX_WORDS']} words. Quote exactly and contiguously, {settings['QUOTE_MIN_WORDS']}-{settings['QUOTE_MAX_WORDS']} words, no ellipsis. Keep numbers, units, hedges and qualifiers exactly. No unsupported causal wording. Attribute prior work correctly. Prefer findings, statistics, definitions, methods and limitations. At most {settings['CLAIMS_PER_SOURCE_MAX']} claims. If topic is not addressed, use an empty claims list.")
    user=json.dumps({"topic":topic,"title":source.get("title"),"evidence":source.get("text","")[:settings["MAX_TEXT_CHARS"]]},ensure_ascii=False)
    out=ask_llm(prompt_task,system,user,"strong",2500,0,True); raw=out.get("claims",[]) if isinstance(out,dict) else []
    valid=[]
    for c in raw:
        txt=str(c.get("claim","")).strip();q=str(c.get("evidence_quote","")).strip();qw=word_count(q)
        if txt and settings["QUOTE_MIN_WORDS"]<=qw<=settings["QUOTE_MAX_WORDS"] and word_count(txt)<=settings["CLAIM_MAX_WORDS"] and q in source.get("text",""):
            valid.append({"source_id":source["source_id"],"text":txt,"evidence_quote":q,"claim_type":c.get("claim_type","finding"),"numbers":extract_numbers(txt),"corroborated_by":[],"validation":{"quote_score":None,"quote_found":False,"numbers_ok":False,"entities_ok":False,"entailment":"unchecked","verdict":"pending","reason_code":"","reason":"","repaired":False},"theme":"","status":"active"})
    if not valid and len(source.get("text", ""))>=800:
        # Keep the required JSON schema and evidence rules in the retry prompt.
        retry_system=system+" Retry once. Return the same JSON schema. Include only claims supported by exact contiguous quotes from the supplied evidence; if none qualify, return an empty claims list."
        out=ask_llm(prompt_task+" retry",retry_system,user,"strong",2500,0,True)
        for c in out.get("claims",[]):
            txt=str(c.get("claim","")).strip();q=str(c.get("evidence_quote","")).strip()
            if txt and q in source.get("text","") and settings["QUOTE_MIN_WORDS"]<=word_count(q)<=settings["QUOTE_MAX_WORDS"] and word_count(txt)<=settings["CLAIM_MAX_WORDS"]:
                valid.append({"source_id":source["source_id"],"text":txt,"evidence_quote":q,"claim_type":c.get("claim_type","finding"),"numbers":extract_numbers(txt),"corroborated_by":[],"validation":{"quote_score":None,"quote_found":False,"numbers_ok":False,"entities_ok":False,"entailment":"unchecked","verdict":"pending","reason_code":"","reason":"","repaired":False},"theme":"","status":"active"})
    source["summary"]=" ".join(str(out.get("summary","")).split()[:60])
    return valid
def extract_claims(topic,source,settings=None):return _claim("Claim extraction",source,topic,settings or SETTINGS)
def extract_all_claims(topic,sources,settings=None):
    settings=settings or SETTINGS;claims=[];source_scores={s["source_id"]:s.get("credibility",{}).get("score",0) for s in sources}
    failed=[]
    for s in sources:
        try:
            claims.extend(extract_claims(topic,s,settings))
            s.pop("claim_extraction_error",None)
        except Exception as e:
            message=str(e)[:300]
            s["claim_extraction_error"]=message
            failed.append(s.get("source_id","unknown"))
            warn(f"Claim extraction skipped source {s.get('source_id','unknown')}: {message}")
    if failed:
        warn(f"Claim extraction completed with {len(failed)} failed source(s) out of {len(sources)}; successful source claims were retained.")
    if not claims:
        raise StageError(f"No claims could be extracted from {len(sources)} selected sources. Check Groq responses and source text, then retry.")
    # deterministic near-duplicate filtering; keep stronger source's claim
    dedup=[]
    for c in claims:
        dup=None
        for d in dedup:
            a=set(normalize(c["text"]).split());b=set(normalize(d["text"]).split());similarity=len(a&b)/max(1,len(a|b))
            if c["source_id"]!=d["source_id"] and similarity>=.90:dup=d;break
            if c["source_id"]==d["source_id"] and difflib.SequenceMatcher(None,normalize(c["text"]),normalize(d["text"])).ratio()>=.90:dup=d;break
        if dup:
            if c["source_id"]!=dup["source_id"]:
                other_id=dup["source_id"] if source_scores.get(dup["source_id"],0)>source_scores.get(c["source_id"],0) else c["source_id"]
                if other_id not in dup["corroborated_by"]:dup["corroborated_by"].append(other_id)
                if source_scores.get(c["source_id"],0)>source_scores.get(dup["source_id"],0):
                    idx=dedup.index(dup);c["corroborated_by"]=list(dict.fromkeys(dup.get("corroborated_by",[])+[dup["source_id"]]));dedup[idx]=c
        else:dedup.append(c)
    for i,c in enumerate(dedup,1):c["claim_id"]=new_id("C",i)
    return dedup

def validate_claim_deterministic(claim,source,settings=None):
    settings=settings or SETTINGS;v=claim.setdefault("validation",{}); q=claim.get("evidence_quote",""); text=source.get("text","")
    # Accept punctuation and spacing differences, but require every quoted word
    # to appear as one contiguous sequence in the retrieved source text.
    quote_key=" ".join(re.findall(r"\w+",normalize(q),flags=re.UNICODE))
    text_key=" ".join(re.findall(r"\w+",normalize(text),flags=re.UNICODE))
    score=100 if quote_key and quote_key in text_key else 0
    v["quote_score"]=score;v["quote_found"]=score==100 and word_count(q)>=settings["QUOTE_MIN_WORDS"]
    if not v["quote_found"]:v.update(verdict="rejected",reason_code="QUOTE_NOT_FOUND",reason="Evidence quote was not found in source text.");return False
    qnums=extract_numbers(q); cn=extract_numbers(claim.get("text",""));v["numbers_ok"]=all(n in qnums for n in cn)
    if not v["numbers_ok"]:v.update(verdict="rejected",reason_code="NUMBER_MISMATCH",reason="A number in the claim is absent from its evidence quote.");return False
    # Key named entities/acronyms/technical hyphenated terms must be in quote or title.
    entities=set(re.findall(r"\b(?:[A-Z][A-Za-z0-9-]{2,}|[A-Za-z]{2,}-[A-Za-z0-9-]+)\b",claim.get("text","")))
    hay=normalize(q+" "+source.get("title","")); bad=[e for e in entities if normalize(e) not in hay]
    v["entities_ok"]=not bad
    return True

def validate_batch_llm(claims,sources):
    inputs=[]
    for c in claims:
        src=sources.get(c["source_id"],{});txt=src.get("text","");idx=txt.find(c.get("evidence_quote",""));a=max(0,idx-300);b=min(len(txt),idx+len(c.get("evidence_quote",""))+300)
        inputs.append({"claim_id":c["claim_id"],"claim":c["text"],"evidence_quote":c["evidence_quote"],"surrounding":txt[a:b]})
    system="Judge only from quote and surrounding text. Supported only if every subject, number, qualifier, direction and causal statement is stated or directly follows. Added causality, wider scope, dropped hedges, changed numbers/names are unsupported. When unsure answer partial. Return JSON {\"verdicts\":[{\"claim_id\":str,\"verdict\":\"supported|partial|unsupported\",\"reason\":str}]}"
    out=ask_llm("Claim meaning validation",system,json.dumps(inputs,ensure_ascii=False),"fast",800,0,True)
    return {x["claim_id"]:x for x in out.get("verdicts",[])}
def validate_claims(claims,sources_by_id,settings=None):
    settings=settings or SETTINGS;pending=[]
    for c in claims:
        src=sources_by_id.get(c["source_id"],{})
        if validate_claim_deterministic(c,src,settings):pending.append(c)
    for i in range(0,len(pending),settings["VALIDATION_BATCH"]):
        batch=pending[i:i+settings["VALIDATION_BATCH"]]
        try:out=validate_batch_llm(batch,sources_by_id)
        except Exception as e:warn(f"Claim meaning validation failed: {e}");out={}
        for c in batch:
            v=c["validation"];x=out.get(c["claim_id"],{});decision=x.get("verdict","unsupported");reason=x.get("reason","No valid meaning check was returned.")
            if decision=="partial":
                try:
                    fixed=ask_llm("Repair claim","Rewrite this claim to state only what its exact quote supports. Return JSON {\"claim\":string}. Preserve numbers and hedges.",json.dumps({"claim":c["text"],"quote":c["evidence_quote"]}),"strong",300,0,True)
                    old=c["text"];c["text"]=fixed.get("claim",old);c["numbers"]=extract_numbers(c["text"]);c["validation"]["repaired"]=True
                    if validate_claim_deterministic(c,sources_by_id[c["source_id"]],settings):
                        try:decision=validate_batch_llm([c],sources_by_id).get(c["claim_id"],{}).get("verdict","unsupported")
                        except Exception:decision="unsupported"
                    else:decision="unsupported"
                except Exception:decision="unsupported"
            if decision=="supported" and v.get("entities_ok",True):v.update(verdict="supported",entailment="supported",reason_code="",reason=reason)
            else:
                code="ENTITY_MISMATCH" if not v.get("entities_ok",True) else "OVERGENERALIZED" if decision=="partial" else "NOT_SUPPORTED"
                v.update(verdict="rejected",entailment=decision,reason_code=code,reason=reason)
    for i,c in enumerate(claims,1):c["claim_id"]=new_id("C",i)
    counts=Counter(c["validation"]["verdict"] for c in claims);reasons=Counter(c["validation"].get("reason_code") for c in claims if c["validation"].get("reason_code"))
    return claims,{"counts":dict(counts),"reasons":dict(reasons),"support_rate":counts.get("supported",0)/max(1,len(claims)),"rejected":[c for c in claims if c["validation"]["verdict"]=="rejected"]}

class ClaimStore:
    def __init__(self,claims,sources=None):self.claims=claims;self.sources=sources or {}
    def usable_claims(self):return [c for c in self.claims if c.get("validation",{}).get("verdict")=="supported" and c.get("status")=="active"]
    def get(self,claim_id):return next((c for c in self.claims if c.get("claim_id")==claim_id),None)
    def by_source(self,source_id):return [c for c in self.claims if c.get("source_id")==source_id]
    def by_type(self,claim_type):return [c for c in self.usable_claims() if c.get("claim_type")==claim_type]
    def by_theme(self,theme):return [c for c in self.usable_claims() if c.get("theme")==theme]
    def add(self,claims):self.claims.extend(claims)
    def stats(self):return dict(Counter(c.get("validation",{}).get("verdict") for c in self.claims))
    def corroboration(self,claim_id):
        c=self.get(claim_id);return 1+len(c.get("corroborated_by",[])) if c else 0
    def remove_source(self,source_id):
        removed={c["claim_id"] for c in self.by_source(source_id)}
        for c in self.by_source(source_id):c["status"]="removed"
        return [s["section_id"] for s in ((core._session or {}).get("paper") or {}).get("sections",[]) if any(cid in removed for sentence in s.get("sentences",[]) for cid in sentence.get("claim_ids",[]))]

def plan_outline(topic,store,sources,settings=None,limited=False):
    settings=settings or SETTINGS;claims=store.usable_claims();limited=limited or len(claims)<settings["MIN_USABLE_CLAIMS"]
    if limited:
        sections=[]
        for name,types in [("Introduction",{"background","definition"}),("Findings",set()),("Conclusion",set())]:
            pool=[c for c in claims if not types or c["claim_type"] in types]
            if name=="Findings":pool=[c for c in claims if c not in sections]
            sections.append({"section_id":f"sec{len(sections)+1}","heading":name,"purpose":f"Summarize validated evidence about {topic}.","target_words":max(40,40*len(pool)),"claim_ids":[c["claim_id"] for c in pool]})
        return {"title":topic,"keywords":key_terms(topic)[:6],"limited_evidence":True,"sections":sections}
    src={s["source_id"]:s for s in sources};ranked=sorted(claims,key=lambda c:(len(c.get("corroborated_by",[])),src.get(c["source_id"],{}).get("credibility",{}).get("score",0)),reverse=True)[:60]
    inp=[{"claim_id":c["claim_id"],"text":c["text"],"claim_type":c["claim_type"],"credibility_tier":src.get(c["source_id"],{}).get("credibility",{}).get("tier")} for c in ranked]
    system="Plan a scholarly outline. Always Introduction and Conclusion. Background only with 3+ background/definition claims. Use 2-3 thematic body sections, each >=3 claims. Challenges and Limitations only with >=2 limitation claims. Intro uses background/definitions; conclusion reuses body claims only. A claim in at most 2 sections. Return JSON {title,keywords,sections:[{heading,purpose,claim_ids}]}"
    try:out=ask_llm("Outline planning",system,json.dumps({"topic":topic,"claims":inp}),"strong",1200,0,True)
    except Exception as e:
        warn(f"Outline fallback used: {e}");out={"title":topic,"keywords":key_terms(topic)[:6],"sections":[{"heading":"Introduction","purpose":"Introduce the topic","claim_ids":[c["claim_id"] for c in claims if c["claim_type"] in ("background","definition")]},{"heading":"Findings","purpose":"Synthesize findings","claim_ids":[c["claim_id"] for c in claims]},{"heading":"Conclusion","purpose":"Summarize the evidence","claim_ids":[c["claim_id"] for c in claims]}]}
    sections=[];allowed={c["claim_id"] for c in claims}
    for x in out.get("sections",[]):
        ids=list(dict.fromkeys(cid for cid in x.get("claim_ids",[]) if cid in allowed))
        if len(ids)>=2:sections.append({"section_id":f"sec{len(sections)+1}","heading":x.get("heading","Findings"),"purpose":x.get("purpose","Synthesize evidence"),"claim_ids":ids})
    if not sections: return plan_outline(topic,store,sources,settings,True)
    # Size each section from its actual evidence volume. A fixed word budget
    # divided by claim count made sparse sections ask the writer to invent prose.
    available=max(1,settings["PAPER_TARGET_WORDS"]-150)
    by_id={c["claim_id"]:c for c in claims}
    for section in sections:
        evidence_words=sum(word_count(by_id[cid].get("text","")) for cid in section["claim_ids"] if cid in by_id)
        section["target_words"]=max(40,min(settings["SECTION_MAX_WORDS"],round(evidence_words*1.3)))
    proposed=sum(section["target_words"] for section in sections)
    if proposed>available:
        scale=available/proposed
        for section in sections:section["target_words"]=max(40,round(section["target_words"]*scale))
    return {"title":" ".join(str(out.get("title",topic)).split()[:15]),"keywords":out.get("keywords",key_terms(topic)[:6])[:6],"limited_evidence":False,"sections":sections}

def check_section(draft,claims_by_id,target_words=None,settings=None):
    settings=settings or ((core._session or {}).get("settings") or SETTINGS)
    issues=[];allclaims=[claims_by_id.get(cid) for s in draft.get("sentences",[]) for cid in s.get("claim_ids",[])];allnums={n for c in allclaims if c for n in c.get("numbers",[])}
    factual=[s for s in draft.get("sentences",[]) if s.get("kind")!="connective"]
    connectives=[s for s in draft.get("sentences",[]) if s.get("kind")=="connective"]
    if draft.get("sentences") and len(connectives)/len(draft["sentences"])>.25:issues.append({"sentence_id":"","severity":"block","code":"TOO_MANY_CONNECTIVES","message":"Connective sentences exceed one quarter of the section."})
    seen=set()
    for i,s in enumerate(draft.get("sentences",[]),1):
        ids=s.get("claim_ids",[]);text=s.get("text","");kind=s.get("kind","factual")
        def add(code,msg):issues.append({"sentence_id":s.get("sentence_id",f"{draft.get('section_id')}-s{i}"),"severity":"block","code":code,"message":msg})
        if kind!="connective" and not ids:add("NO_CLAIM_ID","Factual sentence has no validated claim.")
        if any(not claims_by_id.get(cid) or claims_by_id[cid].get("validation",{}).get("verdict")!="supported" for cid in ids):add("UNKNOWN_CLAIM","Sentence uses a missing or unsupported claim.")
        allowed={n for cid in ids if claims_by_id.get(cid) for n in claims_by_id[cid].get("numbers",[])}
        if any(n not in allowed for n in extract_numbers(text)):add("UNSUPPORTED_NUMBER","Sentence contains a number outside its claims.")
        if kind=="connective" and extract_numbers(text):add("CONNECTIVE_HAS_NUMBER","Connective sentence contains a number.")
        if kind=="connective" and re.search(r"\b(found|showed|demonstrated|reported|result|increase|decrease|significant)\b",text,re.I):add("CONNECTIVE_HAS_FINDING","Connective sentence contains a named result or finding.")
        if re.search(r"\[\d+\]|\([A-Z][A-Za-z-]+,?\s+\d{4}\)",text):add("TYPED_CITATION","Citation markers are inserted by code.")
        if re.search(r"\b(always|never|proves|undeniably|all)\b",text,re.I) and not any(re.search(r"\b(always|never|proves|undeniably|all)\b",claims_by_id.get(cid,{}).get("text",""),re.I) for cid in ids):add("OVERCLAIM_WORD","Sentence uses a stronger statement than its claims.")
        norm=normalize(text)
        if norm in seen:issues.append({"sentence_id":s.get("sentence_id"),"severity":"warn","code":"DUPLICATE_SENTENCE","message":"Sentence duplicates an earlier sentence."})
        seen.add(norm)
        claim_text=" ".join(claims_by_id.get(cid,{}).get("text","") for cid in ids)
        if re.search(r"\b(may|might|suggests|could|potential)\b",claim_text,re.I) and not re.search(r"\b(may|might|suggest|could|potential)\b",text,re.I):issues.append({"sentence_id":s.get("sentence_id"),"severity":"warn","code":"HEDGE_DROPPED","message":"A qualifying hedge in the claim may have been dropped."})
        if re.search(r"\b(as an AI|studies show)\b",text,re.I):issues.append({"sentence_id":s.get("sentence_id"),"severity":"warn","code":"FORBIDDEN_PHRASE","message":"Sentence uses a vague or forbidden phrase."})
    if len(factual)==0 and draft.get("sentences"):issues.append({"sentence_id":"","severity":"warn","code":"NO_FACTS","message":"Section has no factual sentences."})
    if target_words:
        actual_words=word_count(" ".join(s.get("text","") for s in draft.get("sentences",[])))
        tolerance=settings["WORD_TOLERANCE"];minimum=round(target_words*(1-tolerance));maximum=round(target_words*(1+tolerance))
        if actual_words<minimum or actual_words>maximum:
            issues.append({"sentence_id":"","severity":"block","code":"LENGTH","message":f"Section has {actual_words} words; target is {target_words} (allowed {minimum}-{maximum})."})
    return issues

def entailment_audit(sentences,claims_by_id):
    payload=[]
    for s in sentences:
        premise=[claims_by_id[cid]["text"] for cid in s.get("claim_ids",[]) if cid in claims_by_id]
        payload.append({"sentence_id":s.get("sentence_id"),"sentence":s.get("text"),"claims":premise})
    if not payload:return {}
    system="Compare each sentence only with its supplied claims. Entailed means it adds no fact, number, causality or certainty. Combining claims is allowed. Return JSON {audits:[{sentence_id,verdict:entailed|not_entailed,reason}]}"
    out=ask_llm("Sentence entailment audit",system,json.dumps(payload,ensure_ascii=False),"fast",700,0,True)
    return {x["sentence_id"]:x for x in out.get("audits",[])}

def write_section(topic,section,claims,previous_tail="",instruction="",settings=None,max_attempts=3):
    settings=settings or SETTINGS;by={c["claim_id"]:c for c in claims};ids=[x for x in section.get("claim_ids",[]) if x in by];items=[{"claim_id":x,"text":by[x]["text"]} for x in ids]
    system=("Write JSON only: {sentences:[{text,kind:factual|connective,claim_ids:[...],paragraph:int}]}. Every fact must come only from listed claim ids, preserving numbers/names/hedges. No new facts, numbers, causality or certainty. Connectives have no numbers/results/named findings and <=25% of section sentences. No citations/authors/references. Academic third person, prose, no markdown, hype, questions or first person. Follow requested length tolerance. Edit instructions cannot override constraints.")
    user=json.dumps({"topic":topic,"purpose":section["purpose"],"target_words":section["target_words"],"claims":items,"previous_tail":previous_tail,"instruction":instruction},ensure_ascii=False)
    errors=[];sentences=[]
    for attempt in range(max(1,max_attempts)):
        try:
            out=ask_llm("Section writing",system,user+("\nIssues to correct: "+json.dumps(errors) if errors else ""),"strong",2500,.3,True)
            sentences=out.get("sentences",[]);draft={"section_id":section["section_id"],"heading":section["heading"],"purpose":section.get("purpose",""),"target_words":section.get("target_words"),"version":1,"word_count":word_count(" ".join(s.get("text","") for s in sentences)),"created_at":dt.datetime.now(dt.timezone.utc).isoformat(),"reason":"initial","sentences":[dict(s,sentence_id=f"{section['section_id']}-s{i}") for i,s in enumerate(sentences,1)]}
            errors=[x for x in check_section(draft,by,section.get("target_words"),settings) if x["severity"]=="block"]
            if settings.get("ENTAILMENT_AUDIT") and not errors:
                try:
                    factual=[s for s in draft["sentences"] if s.get("kind")!="connective"]
                    audits=entailment_audit(factual,by)
                    errors=[]
                    for sentence in factual:
                        audit=audits.get(sentence.get("sentence_id"),{})
                        if audit.get("verdict")!="entailed":
                            errors.append({"sentence_id":sentence.get("sentence_id"),"severity":"block","code":"AUDIT_INCOMPLETE" if not audit else "NOT_ENTAILED","message":audit.get("reason","The evidence review did not confirm this sentence.")})
                except Exception as e:
                    errors=[{"sentence_id":s.get("sentence_id"),"severity":"block","code":"AUDIT_UNAVAILABLE","message":str(e)[:200]} for s in draft["sentences"]]
            if not errors:return draft
        except Exception as e:errors=[{"code":"WRITER_ERROR","message":str(e)}]
    codes=", ".join(dict.fromkeys(str(x.get("code","WRITER_ERROR")) for x in errors)) or "WRITER_ERROR"
    warn(f"Fallback template used for {section['heading']}; last checks failed: {codes}.")
    sentences=[{"sentence_id":f"{section['section_id']}-s{i}","text":by[cid]["text"],"kind":"factual","claim_ids":[cid],"paragraph":1} for i,cid in enumerate(ids,1)]
    return {"section_id":section["section_id"],"heading":section["heading"],"purpose":section.get("purpose",""),"target_words":section.get("target_words"),"version":1,"word_count":word_count(" ".join(x["text"] for x in sentences)),"created_at":dt.datetime.now(dt.timezone.utc).isoformat(),"reason":"fallback_template","fallback_issues":errors,"sentences":sentences}
def write_abstract(topic,sections,claims,sources,limited=False,settings=None,repair_feedback=""):
    settings=settings or SETTINGS;all_claim_count=len(claims)
    ranked=sorted(claims,key=lambda c:(len(c.get("corroborated_by",[])),c.get("source_id")),reverse=True)
    # Give the abstract representative evidence across studies instead of the
    # first several claims from one source.
    claims=[];seen_sources=set()
    for claim in ranked:
        if claim.get("source_id") not in seen_sources:
            claims.append(claim);seen_sources.add(claim.get("source_id"))
        if len(claims)>=8:break
    if len(claims)<8:
        chosen={c.get("claim_id") for c in claims}
        claims.extend(c for c in ranked if c.get("claim_id") not in chosen and len(claims)<12)
    low,high=settings.get("ABSTRACT_WORDS",(120,180))
    final_sections=[{"heading":section.get("heading",""),"sentences":[str(sentence.get("text") or "") for sentence in section.get("sentences",[]) if str(sentence.get("text") or "").strip()]} for section in sections]
    system=f"Write a {low}-{high} word abstract that accurately summarizes the supplied FINAL PAPER SECTIONS and validated claims. Use only those sections and claims; add no external facts or numbers. No citations. Only supplied counts may describe review scope. Mention limited source coverage when applicable. If revision guidance is supplied, follow its requested style and emphasis while preserving factual meaning and evidence limits. Return JSON {{abstract:string}}."
    try:
        abstract=ask_llm("Abstract writing",system,json.dumps({"topic":topic,"final_sections":final_sections,"claims":[c["text"] for c in claims],"source_count":len(sources),"claim_count":all_claim_count,"limited":limited,"repair_feedback":repair_feedback}),"strong",700,.3,True).get("abstract","")
        allowed={n for c in claims for n in c.get("numbers",[])}|{str(len(sources)),str(all_claim_count)}
        if any(n not in allowed for n in extract_numbers(abstract)):raise StageError("Abstract introduced an unsupported number.")
        if settings.get("ENTAILMENT_AUDIT"):
            audits=entailment_audit([{"sentence_id":"abstract","text":abstract,"claim_ids":[c["claim_id"] for c in claims]}],{c["claim_id"]:c for c in claims})
            if audits.get("abstract",{}).get("verdict")=="not_entailed":raise StageError("Abstract added information beyond the claims.")
        return abstract
    except Exception as e:
        warn(f"Abstract fallback used: {e}")
        findings=[]
        for section in sections:
            for sentence in section.get("sentences",[]):
                text=str(sentence.get("text") or "").strip()
                if text and sentence.get("kind")!="connective":findings.append(text)
                if len(findings)>=4:break
            if len(findings)>=4:break
        evidence=" ".join(findings)
        scope="The synthesis is limited to the retrieved sources, and its claims should be checked against the original publications."
        prefix=f"This paper reviews evidence on {topic}. It summarizes {all_claim_count} validated claims from {len(sources)} retrieved academic sources."
        if evidence:return f"{prefix} The findings reported in the final paper include: {evidence} {scope}"
        return f"{prefix} The paper organizes the evidence into its final review sections. {scope}"

def _arxiv_identifier(source):
    candidates=[source.get("doi"),source.get("url"),source.get("provider_id")]
    candidates.extend((source.get("provider_ids") or {}).values())
    patterns=(
        r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:|arxiv\.)(\d{4}\.\d{4,5}(?:v\d+)?|[A-Za-z.-]+/\d{7}(?:v\d+)?)",
    )
    for value in candidates:
        text=str(value or "")
        for pattern in patterns:
            match=re.search(pattern,text,re.I)
            if match:return match.group(1).removesuffix(".pdf")
    return None

def _arxiv_metadata(source,arxiv_id):
    """Enrich a preprint from arXiv's API; never route its ID through CrossRef."""
    import xml.etree.ElementTree as ET
    import requests
    namespace={"atom":"http://www.w3.org/2005/Atom"}
    url="https://export.arxiv.org/api/query"
    source["doi"]=""
    if not re.search(r"arxiv\.org/(?:abs|pdf)/",str(source.get("url") or ""),re.I):
        source["url"]=f"https://arxiv.org/abs/{arxiv_id}"
    for attempt in range(3):
        try:
            response=requests.get(url,params={"id_list":arxiv_id},timeout=15,headers={"User-Agent":"PaperPilot/1.0"})
            if response.status_code==429 or response.status_code>=500:
                if attempt<2:
                    time.sleep(min(4,2**attempt));continue
            response.raise_for_status()
            entry=ET.fromstring(response.text).find("atom:entry",namespace)
            if entry is None:
                warn("arXiv metadata was not found for a selected preprint.")
                return source
            source["title"]=source.get("title") or " ".join((entry.findtext("atom:title",default="",namespaces=namespace)).split())
            source["authors"]=source.get("authors") or [x.findtext("atom:name",default="",namespaces=namespace) for x in entry.findall("atom:author",namespace)]
            published=entry.findtext("atom:published",default="",namespaces=namespace)
            source["year"]=source.get("year") or (int(published[:4]) if published[:4].isdigit() else None)
            source["venue"]=source.get("venue") or "arXiv preprint"
            source["source_type"]="preprint"
            return source
        except requests.RequestException as exc:
            if attempt<2 and (not getattr(exc,"response",None) or exc.response.status_code>=500):
                time.sleep(min(4,2**attempt));continue
            warn(f"arXiv metadata lookup failed ({type(exc).__name__}).")
            return source
        except Exception as exc:
            warn(f"arXiv metadata lookup failed ({type(exc).__name__}).")
            return source
    return source

def _crossref(source):
    doi=normalize_doi(source.get("doi"))
    arxiv_id=_arxiv_identifier(source)
    if not doi:
        return _arxiv_metadata(source,arxiv_id) if arxiv_id else source
    if all(source.get(k) for k in ("venue","volume","issue","pages","authors","year")):return source
    try:
        import urllib.parse
        from modules.core import http_get_json
        cfg=(core._session or {}).get("settings",SETTINGS)
        data=http_get_json("https://api.crossref.org/works/"+urllib.parse.quote(doi,safe="/"),{"mailto":cfg.get("CONTACT_EMAIL") or None}).get("message",{})
        source["venue"]=source.get("venue") or ((data.get("container-title") or [""])[0]);source["volume"]=source.get("volume") or data.get("volume","");source["issue"]=source.get("issue") or data.get("issue","");source["pages"]=source.get("pages") or data.get("page","");source["article_number"]=source.get("article_number") or data.get("article-number","")
        if not source.get("authors"):source["authors"]=[" ".join(x for x in [a.get("given"),a.get("family")] if x) for a in data.get("author",[])]
        if not source.get("year"):
            dp=(data.get("issued",{}).get("date-parts") or [[None]])[0];source["year"]=dp[0] if dp else None
    except Exception as e:warn(f"CrossRef metadata lookup failed ({type(e).__name__}); existing source details were retained.")
    return source
def enrich_metadata(source):return _crossref(source)
def format_authors(names):
    def one(name):
        parts=str(name).split(",",1)
        if len(parts)==2:surname=parts[0].strip();given=parts[1].strip()
        else:
            toks=str(name).split();particles={"van","von","de","del","da","di","bin","al"};cut=len(toks)-1
            while cut>0 and toks[cut-1].rstrip("-").lower() in particles:cut-=1
            surname=" ".join(toks[cut:]);given=" ".join(toks[:cut])
        suffix=""
        m=re.match(r"^(.*?)(,?\s+(?:Jr\.?|Sr\.?|III|IV))$",surname,re.I)
        if m:surname=m.group(1);suffix=m.group(2).strip()
        initials=[]
        for word in given.split():
            pieces=[x for x in word.split("-") if x]
            initials.append("-".join(x[0]+"." for x in pieces))
        ini=" ".join(initials)
        return (ini+" " if ini else "")+surname+(", "+suffix if suffix else "")
    a=[one(n) for n in names if n]
    if len(a)>6:return a[0]+" et al."
    if len(a)==2:return " and ".join(a)
    return ", ".join(a[:-1])+(", and " if len(a)>2 else "")+(a[-1] if a else "")
def format_reference(source,accessed_date=None):
    s=source;authors=format_authors(s.get("authors",[])) or "";title=s.get("title","");year=s.get("year");doi=s.get("doi");venue=s.get("venue")
    q=f'"{title},"'
    if s.get("source_type")=="journal":
        tail=f" *{venue}*" if venue else ""
        if s.get("volume"):tail+=f", vol. {s['volume']}"
        if s.get("issue"):tail+=f", no. {s['issue']}"
        if s.get("pages"):tail+=f", pp. {s['pages'].replace('-', '–')}"
        elif s.get("article_number"):tail+=f", Art. no. {s['article_number']}"
        if year:tail+=f", {year}"
        if doi:tail+=f", doi: {doi}"
        return (authors+", " if authors else "")+q+tail+"."
    if s.get("source_type")=="conference":
        tail=(" in *Proc. "+venue+"*" if venue else "")+(f", {year}" if year else "")
        if s.get("pages"):tail+=f", pp. {s['pages'].replace('-', '–')}"
        if doi:tail+=f", doi: {doi}"
        return (authors+", " if authors else "")+q+tail+"."
    if s.get("source_type")=="book":return (authors+", " if authors else "")+f"*{title}*."+(f" {year}." if year else "")
    if s.get("source_type")=="preprint":return (authors+", " if authors else "")+q+f" {venue or 'preprint'}"+(f", {year}" if year else "")+"."
    day=(accessed_date or dt.date.today());month=day.strftime("%b.");return (authors+", " if authors else "")+q+(f" {venue}." if venue else "")+(f" {s.get('url')}" if s.get("url") else "")+f" (accessed {month} {day.day}, {day.year})."
def number_references(paper):
    srcs={s["source_id"]:s for s in paper.get("sources",[])};nums={};refs=[]
    for sec in paper.get("sections",[]):
        for sent in sec.get("sentences",[]):
            sent["citation_numbers"]=[]
            for cid in sent.get("claim_ids",[]):
                c=next((x for x in paper.get("claims",[]) if x["claim_id"]==cid),None)
                if not c:continue
                sid=c["source_id"]
                if sid not in nums and sid in srcs:
                    nums[sid]=len(nums)+1;s=_crossref(srcs[sid]);text=format_reference(s)
                    complete=bool(s.get("title") and s.get("authors") and s.get("year") and (s.get("venue") or s.get("doi") or s.get("url")))
                    refs.append({"number":nums[sid],"source_id":sid,"ieee":text,"complete":complete,"warnings":[] if complete else ["Missing author, title or year"]})
                if sid in nums and nums[sid] not in sent["citation_numbers"]:sent["citation_numbers"].append(nums[sid])
    paper["references"]=refs;return paper
def render_marker(numbers):
    a=sorted(set(numbers));ranges=[];i=0
    while i<len(a):
        j=i
        while j+1<len(a) and a[j+1]==a[j]+1:j+=1
        ranges.append(f"{a[i]}–{a[j]}" if j-i>=2 else ", ".join(str(x) for x in a[i:j+1]));i=j+1
    return "["+"], [".join(ranges)+"]" if ranges else ""
def _cited_sentence(sentence):
    text=sentence.get("text","").rstrip();marker=render_marker(sentence.get("citation_numbers",[]))
    if not marker:return text
    return re.sub(r"([.!?])$",lambda m:marker+m.group(1),text) if re.search(r"[.!?]$",text) else text+" "+marker
def _roman(value):
    vals=((1000,"M"),(900,"CM"),(500,"D"),(400,"CD"),(100,"C"),(90,"XC"),(50,"L"),(40,"XL"),(10,"X"),(9,"IX"),(5,"V"),(4,"IV"),(1,"I"));out=""
    for n,sym in vals:
        while value>=n:out+=sym;value-=n
    return out
def _section_label(index,paper):
    mode=paper.get("section_numbering",SETTINGS.get("SECTION_NUMBERING","arabic"))
    return "" if mode=="none" else _roman(index)+". " if mode=="roman" else f"{index}. "
def apply_citations(paper):
    # Citation numbers remain separate from sentence text; renderer appends markers.
    return paper
def verify_dois(references):
    for ref in references:
        src=next((s for s in ((core._session or {}).get("sources",[])) if s.get("source_id")==ref["source_id"]),None)
        if not src or not src.get("doi"):continue
        try:
            r=requests.get("https://doi.org/"+src["doi"],timeout=15,allow_redirects=True,headers={"User-Agent":"ResearchPaperAgent/1.0"})
            if r.status_code>=400:
                old=src["doi"];src["doi"]="";src["doi_resolves"]=False;ref["warnings"].append("DOI did not resolve and was removed.");ref["ieee"]=ref["ieee"].replace(", doi: "+old,"")
            else:src["doi_resolves"]=True
        except Exception as e:src["doi_resolves"]=None;ref["warnings"].append("DOI resolution could not be checked: "+str(e))
    return references

def validate_citations(paper):
    refs=paper.get("references",[])
    if not refs:raise StageError("The paper has no references; refusing to mark the pipeline complete without citations.")
    numbers=[r.get("number") for r in refs]
    if numbers!=list(range(1,len(refs)+1)):raise StageError("Reference numbering is missing, duplicated, or out of order.")
    incomplete=[r.get("number") for r in refs if not r.get("complete")]
    if incomplete:raise StageError("Reference metadata is incomplete for reference(s): "+", ".join(map(str,incomplete))+". Add missing author, title, year, venue, DOI, or URL metadata.")
    valid=set(numbers)
    for section in paper.get("sections",[]):
        for sentence in section.get("sentences",[]):
            if sentence.get("kind")!="connective" and not sentence.get("citation_numbers"):
                raise StageError(f"Factual sentence {sentence.get('sentence_id','')} has no citation.")
            missing=[n for n in sentence.get("citation_numbers",[]) if n not in valid]
            if missing:raise StageError(f"Sentence {sentence.get('sentence_id','')} cites missing reference(s): {missing}.")
    return True

def check_paper(paper,store,sources,settings=None):
    settings=settings or ((core._session or {}).get("settings") or SETTINGS)
    by={c["claim_id"]:c for c in store.usable_claims()};issues=[]
    sentences=[]
    for sec in paper.get("sections",[]):
        if sec.get("reason")=="fallback_template":
            issues.append({"sentence_id":"","severity":"block","code":"WRITER_FALLBACK","message":f"Section {sec.get('heading','')} is only a claim-copying fallback, not checked prose."})
        issues.extend(check_section(sec,by,sec.get("target_words"),settings));sentences.extend(sec.get("sentences",[]))
    if paper.get("abstract","").endswith(("using validated claims from the retrieved academic sources.", "The synthesis is limited to claims supported by the retrieved academic sources.")):
        issues.append({"sentence_id":"abstract","severity":"block","code":"ABSTRACT_FALLBACK","message":"The abstract is a generic fallback, not a checked summary of the findings."})
    if settings.get("ENTAILMENT_AUDIT"):
        audit_claims=dict(by)
        counts=paper.get("meta",{}).get("counts",{}) or {}
        scope_id="__review_scope__"
        audit_claims[scope_id]={"text":f"The review includes {counts.get('sources',0)} selected sources and {counts.get('claims',0)} supported claims."}
        abstract_claim_ids=list(by)+[scope_id]
        factual_sentences=[s for s in sentences if s.get("kind")!="connective"]
        audit_sentences=[{"sentence_id":"abstract","text":paper.get("abstract",""),"claim_ids":abstract_claim_ids}]+factual_sentences
        for start in range(0,len(audit_sentences),8):
            batch=audit_sentences[start:start+8]
            try:audits=entailment_audit(batch,audit_claims)
            except Exception as e:
                warn(f"Sentence entailment audit unavailable: {e}");audits={}
            for sentence in batch:
                audit=audits.get(sentence.get("sentence_id"),{})
                if audit.get("verdict")!="entailed":
                    code="AUDIT_UNAVAILABLE" if not audit else "NOT_ENTAILED"
                    issues.append({"sentence_id":sentence.get("sentence_id"),"severity":"block","code":code,"message":audit.get("reason","The evidence review did not confirm this sentence.")})
    allowed_abstract_numbers={n for c in by.values() for n in c.get("numbers",[])}
    allowed_abstract_numbers|={str(v) for v in (paper.get("meta",{}).get("counts",{}) or {}).values() if v is not None}
    for n in extract_numbers(paper.get("abstract","")):
        if n not in allowed_abstract_numbers:issues.append({"sentence_id":"abstract","severity":"block","code":"UNSUPPORTED_NUMBER","message":f"Abstract contains unsupported number {n}."})
    for s in sources:
        if s.get("status")=="selected" and not any(any(by.get(cid) and by[cid].get("source_id")==s.get("source_id") for cid in x.get("claim_ids",[])) for x in sentences):
            issues.append({"sentence_id":"","severity":"warn","code":"UNUSED_SOURCE","message":f"Selected source {s.get('source_id')} contributed no sentence."})
    used={n for s in paper.get("sections",[]) for x in s.get("sentences",[]) for n in x.get("citation_numbers",[])}
    for ref in paper.get("references",[]):
        if ref["number"] not in used:issues.append({"sentence_id":"","severity":"warn","code":"UNUSED_REFERENCE","message":f"Reference {ref['number']} is not cited."})
    return issues
def render_markdown(paper):
    out=["# "+paper.get("title","Research paper")]
    if paper.get("quality_status")=="draft_needs_review":out.extend(["","**Draft — needs review.** Some writing or evidence checks remain unresolved; see the session report."])
    if paper.get("author_line"):out.extend(["",paper["author_line"]])
    out.extend(["","**Abstract—** "+paper.get("abstract",""),"","**Index Terms—** "+", ".join(paper.get("keywords",[]))])
    if paper.get("limited_evidence"):out.extend(["","*This review rests on a small number of sources.*"])
    for i,sec in enumerate(paper.get("sections",[]),1):
        out.extend(["",f"## {_section_label(i,paper)}{sec['heading']}"])
        paragraphs={}
        for sent in sec.get("sentences",[]):
            txt=_cited_sentence(sent)
            paragraphs.setdefault(sent.get("paragraph",1),[]).append(txt)
        for ps in paragraphs.values():out.extend([""," ".join(ps)])
    out.extend(["","## References"])
    for r in paper.get("references",[]):out.append(f"[{r['number']}] {r['ieee'].replace('*','*')}")
    return "\n".join(out)
def export_docx(paper,path):
    from docx import Document
    from docx.shared import Inches,Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    doc=Document();sec=doc.sections[0];sec.top_margin=sec.bottom_margin=sec.left_margin=sec.right_margin=Inches(1)
    style=doc.styles["Normal"];style.font.name="Times New Roman";style.font.size=Pt(12)
    p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;r=p.add_run(paper.get("title",""));r.bold=True
    if paper.get("quality_status")=="draft_needs_review":
        p=doc.add_paragraph("DRAFT — NEEDS REVIEW. Some writing or evidence checks remain unresolved.");p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    if paper.get("author_line"):doc.add_paragraph(paper["author_line"])
    p=doc.add_paragraph();r=p.add_run("Abstract— ");r.bold=True;p.add_run(paper.get("abstract",""))
    doc.add_paragraph("Index Terms— "+", ".join(paper.get("keywords",[])))
    if paper.get("limited_evidence"):doc.add_paragraph("This review rests on a small number of sources.")
    for i,secx in enumerate(paper.get("sections",[]),1):
        h=_section_label(i,paper)+secx["heading"]
        doc.add_heading(h,level=1)
        for sent in secx.get("sentences",[]):
            p=doc.add_paragraph(_cited_sentence(sent));p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    doc.add_heading("References",level=1)
    for r in paper.get("references",[]):
        p=doc.add_paragraph(f"[{r['number']}] {r['ieee']}");p.paragraph_format.left_indent=Inches(.25);p.paragraph_format.first_line_indent=Inches(-.25)
        # Mark *...* ranges as italics.
        raw=r["ieee"];p.clear(); chunks=re.split(r"(\*[^*]+\*)",raw)
        for ch in chunks:
            run=p.add_run(ch[1:-1] if ch.startswith("*") and ch.endswith("*") else ch);run.italic=ch.startswith("*") and ch.endswith("*")
    try:doc.save(path);return path
    except Exception as e:warn(f"Word export failed; Markdown remains available: {e}");return None
def export_json(session,path):
    try:Path(path).write_text(json.dumps(session,ensure_ascii=False,indent=2,default=str),encoding="utf-8");return path
    except Exception as e:warn(f"JSON export failed: {e}");return None
def download(path):
    try:
        from google.colab import files
        files.download(path)
    except Exception:pass
    return path

def build_report(session):
    src={s["source_id"]:s for s in session.get("sources",[])};claims={c["claim_id"]:c for c in session.get("claims",[])};paper=session.get("paper") or {};rows=[];fact=conn=0
    for sec in paper.get("sections",[]):
        for sent in sec.get("sentences",[]):
            if sent.get("kind")=="connective":conn+=1;continue
            fact+=1
            cs=[claims[cid] for cid in sent.get("claim_ids",[]) if cid in claims];ss=[src.get(c.get("source_id"),{}) for c in cs]
            rows.append({"section":sec["heading"],"sentence_id":sent.get("sentence_id"),"sentence":sent.get("text"),"citation_numbers":sent.get("citation_numbers",[]),"claim_ids":[c.get("claim_id") for c in cs],"claim_texts":[c.get("text") for c in cs],"evidence_quotes":[c.get("evidence_quote") for c in cs],"source_titles":[s.get("title") for s in ss],"dois":[s.get("doi") for s in ss],"validation_verdicts":[c.get("validation",{}).get("verdict") for c in cs],"credibility_tiers":[s.get("credibility",{}).get("tier") for s in ss]})
    active_claims=[c for c in claims.values() if c.get("status")=="active" and src.get(c.get("source_id"),{}).get("status")!="removed_by_user"]
    supported=sum(c.get("validation",{}).get("verdict")=="supported" for c in active_claims)
    src_reasons=Counter(s.get("reject_reason") for s in session.get("sources",[]) if s.get("reject_reason"));claim_reasons=Counter(c.get("validation",{}).get("reason_code") for c in active_claims if c.get("validation",{}).get("reason_code"));refs=paper.get("references",[])
    cited_source_ids={r.get("source_id") for r in refs};cited_sources=[src[sid] for sid in cited_source_ids if sid in src]
    factual_total=sum(sent.get("kind")!="connective" for sec in paper.get("sections",[]) for sent in sec.get("sentences",[]))
    factual_cited=sum(sent.get("kind")!="connective" and bool(sent.get("citation_numbers")) for sec in paper.get("sections",[]) for sent in sec.get("sentences",[]))
    fallback_sections=[sec.get("heading") for sec in paper.get("sections",[]) if sec.get("reason")=="fallback_template"]
    summary={"quality_status":session.get("quality_status","unknown"),"blocking_quality_issues":[issue for issue in session.get("paper_issues",[]) if issue.get("severity")=="block"],"sources_searched":len(session.get("sources",[])),"sources_selected":sum(s.get("status")=="selected" for s in session.get("sources",[])),"sources_rejected":sum(s.get("status")=="rejected" for s in session.get("sources",[])),"source_rejection_reasons":dict(src_reasons),"journal_conference_references":sum(s.get("source_type") in {"journal","conference"} for s in cited_sources),"preprint_references":sum(s.get("source_type")=="preprint" for s in cited_sources),"claims_extracted":len(active_claims),"claims_supported":supported,"claims_rejected":sum(c.get("validation",{}).get("verdict")=="rejected" for c in active_claims),"claim_rejection_reasons":dict(claim_reasons),"support_rate":supported/max(1,len(active_claims)),"factual_sentences":fact,"factual_sentences_cited":factual_cited,"citation_coverage":factual_cited/max(1,factual_total),"connective_sentences":conn,"references":len(refs),"complete_references":sum(r.get("complete") for r in refs),"doi_count":sum(bool(s.get("doi")) for s in cited_sources),"doi_resolved":sum(s.get("doi_resolves") is True for s in cited_sources),"doi_warnings":sum(any("DOI" in w for w in r.get("warnings",[])) for r in refs),"fallback_sections":fallback_sections,"token_usage":session.get("token_usage"),"elapsed_seconds":session.get("elapsed_seconds"),"warnings":session.get("warnings",[])}
    result={"sentence_table":rows,"summary":summary,"appendix":{"rejected_sources":[{"source_id":s["source_id"],"title":s.get("title"),"reason":s.get("reject_reason")} for s in session.get("sources",[]) if s.get("status")=="rejected"],"rejected_claims":[{"claim_id":c["claim_id"],"text":c["text"],"reason":c.get("validation",{}).get("reason")} for c in active_claims if c.get("validation",{}).get("verdict")=="rejected"]},"note":"This paper is machine assisted and every reference should be checked by a person before submission."}
    session["report"]=result;return result

def export_report_csv(session,path):
    import csv
    report=session.get("report") or build_report(session);rows=report.get("sentence_table",[])
    with open(path,"w",newline="",encoding="utf-8-sig") as f:
        if rows:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader()
            for row in rows:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()})
    return str(path)

def display_report(session):
    report=session.get("report") or build_report(session)
    try:
        import pandas as pd
        from IPython.display import display
        display(pd.DataFrame(report.get("sentence_table",[])))
    except Exception:return report
    return report

def _check_and_repair_paper(session):
    """Make one targeted repair pass, then retain a reviewable draft if needed."""
    paper=session.get("paper") or {};cfg=session["settings"]
    store=ClaimStore(session.get("claims",[]));by={c["claim_id"]:c for c in store.usable_claims()}
    issues=check_paper(paper,store,session.get("sources",[]),cfg)
    blocks=[issue for issue in issues if issue.get("severity")=="block"]
    if not blocks:
        session["quality_status"]="passed";paper["quality_status"]="passed"
        return issues

    plans={section.get("section_id"):section for section in (session.get("outline") or {}).get("sections",[])}
    for index,section in enumerate(list(paper.get("sections",[]))):
        sid=section.get("section_id","")
        local=[issue for issue in blocks if issue.get("sentence_id","").startswith(sid+"-") or (issue.get("code")=="WRITER_FALLBACK" and section.get("heading","") in issue.get("message",""))]
        if not local:continue
        plan=plans.get(sid) or {**section,"claim_ids":list(dict.fromkeys(cid for sent in section.get("sentences",[]) for cid in sent.get("claim_ids",[])))}
        plan={**plan,"section_id":sid,"heading":section.get("heading",plan.get("heading","Findings")),"purpose":section.get("purpose",plan.get("purpose","Synthesize supported evidence")),"target_words":section.get("target_words",plan.get("target_words",60))}
        claims=[by[cid] for cid in plan.get("claim_ids",[]) if cid in by]
        if not claims:continue
        feedback="Repair the previous section using only the supplied supported claims. Previous blocking checks: "+"; ".join(issue.get("code","")+": "+issue.get("message","") for issue in local[:5])
        repaired=write_section(session["topic"],plan,claims,settings=cfg,instruction=feedback,max_attempts=1)
        repaired["version"]=section.get("version",1)
        if repaired.get("reason")!="fallback_template":repaired["reason"]="check_stage_repair"
        paper["sections"][index]=repaired

    abstract_blocks=[issue for issue in blocks if issue.get("sentence_id")=="abstract" or issue.get("code")=="ABSTRACT_FALLBACK"]
    if abstract_blocks:
        selected=[source for source in session.get("sources",[]) if source.get("status")=="selected"]
        try:
            paper["abstract"]=write_abstract(session["topic"],paper.get("sections",[]),store.usable_claims(),selected,paper.get("limited_evidence",False),cfg,"Rewrite the abstract using only the supplied supported claims and review scope. Avoid claims, numbers, or benefits not directly supported.")
        except Exception as exc:
            warn(f"Abstract repair attempt failed: {str(exc)[:200]}")

    issues=check_paper(paper,store,session.get("sources",[]),cfg)
    blocks=[issue for issue in issues if issue.get("severity")=="block"]
    if blocks:
        session["quality_status"]="draft_needs_review"
        paper["quality_status"]="draft_needs_review"
        warning=f"Draft continues with {len(blocks)} unresolved quality issue(s); review the paper issues before use."
        session.setdefault("warnings",[]).append(warning);warn(warning)
    else:
        session["quality_status"]="passed"
        paper["quality_status"]="passed"
    return issues

def run_stage(session,stage_name):
    core.bind_session(session);cfg=session["settings"];sources=session.get("sources",[]);stage_status=session["stage_status"]
    stage_banner(stage_name)
    with stage_timer(stage_name):
        if stage_name=="search":session["sources"]=search_sources(session["topic"],cfg)
        elif stage_name=="relevance":session["sources"]=filter_relevance(session["topic"],sources,cfg)
        elif stage_name=="select":
            selected,reserve=select_sources(sources,cfg);session["selected_ids"]=[s["source_id"] for s in selected];session["reserve_ids"]=[s["source_id"] for s in reserve]
            for s in selected:log("select",f"{s['source_id']} | {truncate_at_sentence(s.get('title',''),70)} | {s.get('year')} | {s.get('source_type')} | citations {s.get('cited_by_count')} | relevance {s.get('relevance',{}).get('score')} | credibility {s.get('credibility',{}).get('score')} ({s.get('credibility',{}).get('tier')}) | selected")
        elif stage_name=="extract":
            by={s["source_id"]:s for s in sources};sel=[by[x] for x in session.get("selected_ids",[])];res=[by[x] for x in session.get("reserve_ids",[])];session["selected_ids"]=[s["source_id"] for s in extract_for_selected(sel,res,cfg,session["topic"])[0]]
        elif stage_name=="gate":
            by={s["source_id"]:s for s in sources};sel=[by[x] for x in session.get("selected_ids",[])];g=source_gate(sel,cfg);session["gate"]=g
            if not g["ok"]:raise StageError(g["message"])
            if g["level"]=="limited" and not cfg.get("ALLOW_LIMITED"):
                try:answer=input(g["message"]+" Continue with limited evidence? Type yes: ").strip().lower()
                except EOFError:answer="no"
                if answer!="yes":raise StageError(g["message"]+" Set ALLOW_LIMITED=True or restart and type yes to continue.")
        elif stage_name=="claims":
            by={s["source_id"]:s for s in sources};session["claims"]=extract_all_claims(session["topic"],[by[x] for x in session.get("selected_ids",[])],cfg)
        elif stage_name=="validate":
            session["claims"],session["validation_report"]=validate_claims(session.get("claims",[]),{s["source_id"]:s for s in sources},cfg)
        elif stage_name=="outline":
            by={s["source_id"]:s for s in sources};sel=[by[x] for x in session.get("selected_ids",[])];session["outline"]=plan_outline(session["topic"],ClaimStore(session.get("claims",[])),sel,cfg,(session.get("gate") or {}).get("level")=="limited")
        elif stage_name=="write":
            by={c["claim_id"]:c for c in ClaimStore(session.get("claims",[])).usable_claims()};drafts=[];tail=""
            for sec in session["outline"]["sections"]:
                d=write_section(session["topic"],sec,[by[x] for x in sec["claim_ids"] if x in by],tail,settings=cfg);drafts.append(d);tail=" ".join(x["text"] for x in d["sentences"][-2:])
            abstract=write_abstract(session["topic"],drafts,list(by.values()),[s for s in sources if s["source_id"] in session.get("selected_ids",[])],session["outline"].get("limited_evidence"),cfg)
            session["paper"]={"title":session["outline"]["title"],"abstract":abstract,"keywords":session["outline"]["keywords"],"sections":drafts,"references":[],"sources":[s for s in sources if s["source_id"] in session.get("selected_ids",[])],"claims":session["claims"],"limited_evidence":session["outline"].get("limited_evidence"),"author_line":cfg.get("AUTHOR_LINE",""),"section_numbering":cfg.get("SECTION_NUMBERING","arabic"),"meta":{"topic":session["topic"],"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"counts":{"sources":len(session.get("selected_ids",[])),"claims":len(ClaimStore(session.get("claims",[])).usable_claims())},"models":{"strong":cfg["MODEL_STRONG"],"fast":cfg["MODEL_FAST"]}}}
            session["versions"]={x["section_id"]:[x] for x in drafts}
        elif stage_name=="check":
            session["paper_issues"]=_check_and_repair_paper(session)
        elif stage_name=="cite":
            number_references(session["paper"]);verify_dois(session["paper"]["references"]);validate_citations(session["paper"])
        elif stage_name=="assemble":session["markdown"]=render_markdown(session["paper"])
        elif stage_name=="report":session["report"]=build_report(session)
        else:raise ValueError(f"Unknown stage: {stage_name}")
    stage_status[stage_name]="done";save_state(session);return session

def estimate_tokens(settings=None):
    s=settings or SETTINGS;estimate={"query_expansion":500,"relevance":3*1500,"claims":s["SOURCES_TARGET"]*3000,"validation":5*1800,"outline":3000,"writing":(6+1)*2500,"audit":8*1500}
    total=sum(estimate.values());print("Estimated visible tokens by stage:",estimate,"total:",total,"plus hidden reasoning; budget:",s["DAILY_TOKEN_LIMIT"]);return estimate
def run_pipeline(topic,settings=None,stop_after=None,resume=True):
    cfg=dict(settings or SETTINGS);s=None
    if resume:
        try:
            pointer=json.loads((Path(cfg["STATE_DIR"])/"last_session.json").read_text(encoding="utf-8"))
            if pointer.get("topic")==topic:s=load_state(pointer["session_id"])
        except Exception:pass
    if s is None:s=create_session(topic,cfg)
    core.bind_session(s);estimate_tokens(cfg);start=time.monotonic()
    if stop_after and stop_after not in STAGES:raise ValueError("stop_after must be a named pipeline stage")
    for name in STAGES:
        if resume and s["stage_status"].get(name)=="done":continue
        try:run_stage(s,name)
        except (StageError,NoSourcesFound,SearchUnavailable,BudgetExceeded,DailyLimitReached,Exception) as e:
            s["stage_status"][name]="failed";warn(str(e));save_state(s);print(f"Pipeline stopped at {name}: {e}");break
        if stop_after==name:break
    s["elapsed_seconds"]+=time.monotonic()-start
    if s.get("report"):
        s["report"].setdefault("summary",{})["elapsed_seconds"]=s["elapsed_seconds"]
        s["report"]["summary"]["token_usage"]=s.get("token_usage")
    save_state(s);return s
def reset_stage(session,stage_name):
    if stage_name not in STAGES:raise ValueError("Unknown pipeline stage: "+str(stage_name))
    i=STAGES.index(stage_name)
    for name in STAGES[i:]:session["stage_status"][name]="pending"
    if i<=0:session["sources"]=[]
    if i<=5:session["claims"]=[]
    if i<=6:session.pop("validation_report",None)
    if i<=7:session["outline"]=None
    if i<=8:session["paper"]=None
    if i<=9:session.pop("paper_issues",None)
    if i<=9:session.pop("quality_status",None)
    if i<=10 and session.get("paper"):
        session["paper"]["references"]=[]
    if i<=11:session.pop("markdown",None)
    if i<=12:session["report"]=None
    save_state(session);return session

def update_edit_log(session,text):session.setdefault("edit_log",[]).append(text);session["edit_log"]=session["edit_log"][-SETTINGS["EDIT_LOG_LINES"]:]
def diff_section(session,section_id,v_old,v_new):
    versions=session["versions"].get(section_id,[]);a=next(x for x in versions if x["version"]==v_old);b=next(x for x in versions if x["version"]==v_new)
    return "\n".join(difflib.unified_diff([x["text"] for x in a["sentences"]],[x["text"] for x in b["sentences"]],fromfile=f"v{v_old}",tofile=f"v{v_new}",lineterm=""))
def undo_last_edit(session):
    records=session.get("edit_records",[])
    if not records:return {"applied":False,"message":"There is nothing to undo."}
    record=records.pop();paper=session.get("paper") or {}
    if "previous_selected_ids" in record:session["selected_ids"]=record["previous_selected_ids"]
    if "previous_abstract" in record:paper["abstract"]=record["previous_abstract"]
    if "previous_meta" in record:paper["meta"]=record["previous_meta"]
    for sec_id,version in record.get("previous_versions",{}).items():
        old=record.get("previous_sections",{}).get(sec_id) or next((x for x in session["versions"].get(sec_id,[]) if x["version"]==version),None)
        if old:
            found=False
            for i,s in enumerate(paper.get("sections",[])):
                if s["section_id"]==sec_id:paper["sections"][i]=old;found=True
            if not found:paper.setdefault("sections",[]).append(old)
    for item in record.get("status_changes",[]):
        target=next((x for x in session.get(item["kind"],[]) if x.get(item["key"])==item["id"]),None)
        if target:target[item["field"]]=item["old"]
    order=record.get("previous_section_order")
    if order:
        positions={sid:i for i,sid in enumerate(order)};paper["sections"].sort(key=lambda x:positions.get(x.get("section_id"),len(positions)))
    number_references(paper)
    session["markdown"]=render_markdown(paper)
    session["report"]=build_report(session)
    update_edit_log(session,"Undid the last edit")
    save_state(session)
    return {"applied":True,"message":"The last edit was undone."}

def _canonical_target_name(value):
    value=normalize(str(value or "")).lower()
    value=value.replace("&", " and ")
    value=re.sub(r"[^\w\s-]", " ", value)
    value=re.sub(r"\b(the|section|part)\b", " ", value)
    value=re.sub(r"\s+", " ", value).strip()
    aliases={"intro":"introduction"}
    if value in aliases:return aliases[value]
    words=value.split()
    if words and words[-1].endswith("s") and len(words[-1])>3 and words[-1] not in ("analysis",):words[-1]=words[-1][:-1]
    return " ".join(words)

def _resolve_section_targets(value,sections):
    wanted=_canonical_target_name(value)
    if not wanted:return []
    exact=[s for s in sections if _canonical_target_name(s.get("heading"))==wanted]
    if len(exact)==1:return [exact[0]["section_id"]]
    if len(exact)>1:return []
    contained=[s for s in sections if wanted in _canonical_target_name(s.get("heading")) or _canonical_target_name(s.get("heading")) in wanted]
    if len(contained)==1:return [contained[0]["section_id"]]
    close=difflib.get_close_matches(wanted,[_canonical_target_name(s.get("heading")) for s in sections],n=2,cutoff=.78)
    if len(close)==1:
        return [s["section_id"] for s in sections if _canonical_target_name(s.get("heading"))==close[0]]
    return []

def _targets_in_text(text,sections):
    low=normalize(str(text or "")).lower()
    if re.search(r"\b(abstract|summary)\b",low):return "abstract",[]
    hits=[]
    for section in sections:
        heading=_canonical_target_name(section.get("heading"))
        if heading and re.search(r"(?<!\w)"+re.escape(heading)+r"(?!\w)",_canonical_target_name(low)):
            hits.append(section["section_id"])
    if hits:
        heading_by_id={s["section_id"]:_canonical_target_name(s.get("heading")) for s in sections}
        longest=max(len(heading_by_id[sid]) for sid in hits)
        hits=[sid for sid in hits if len(heading_by_id[sid])==longest]
        return ("section",hits) if len(hits)==1 else (None,[])
    # Match a short reply such as “Conclusion” to headings such as “Conclusions”.
    for word in re.findall(r"[\w-]+",low):
        hits.extend(_resolve_section_targets(word,sections))
    hits=list(dict.fromkeys(hits))
    return ("section",hits) if len(hits)==1 else (None,[])

def interpret_edit(message,session,force_edit=False):
    msg=str(message).strip();low=msg.lower();paper=session.get("paper") or {};sections=paper.get("sections",[])
    result={"raw_message":msg,"intent":"UNKNOWN","target_section_ids":[],"target_kind":None,"instruction":msg,"params":{},"needs_clarification":False,"clarifying_question":""}
    target_kind,explicit_targets=_targets_in_text(msg,sections)
    if target_kind=="abstract":result["target_kind"]="abstract"
    elif explicit_targets:result.update(target_kind="section",target_section_ids=explicit_targets)
    if re.search(r"\b(undo|go back|revert)\b",low):result["intent"]="UNDO";return result
    if re.search(r"\b(show|list|explain)\b",low):
        result["intent"]="SHOW";result["params"]["what"]="sources" if "source" in low else "references" if "reference" in low else "claims" if "claim" in low else "sentence"
        m=re.search(r"\b(?:sentence|row)\s*(\d+)\b",low)
        if m:result["params"]["row"]=m.group(1)
        for s in sections:
            if s["heading"].lower() in low:result["target_section_ids"].append(s["section_id"])
        return result
    patterns=[("SHORTEN",r"\b(shorten|make .* shorter|condense|more concise)\b"),("EXPAND",r"\b(expand|add more detail)\b"),("REMOVE_SOURCE",r"\b(remove|delete)\s+(?:source\s*)?(?:\[?(\d+)\]?)?"),("ADD_MORE",r"\b(add more|find more|search for more)\b"),("TONE",r"\b(formal|simpler|more concise|neutral tone|more natural|less generic|less ai[- ]generated|polish)\b"),("REWRITE",r"\b(rewrite|regenerate|rephrase|improve|make .* natural)\b")]
    for intent,pat in patterns:
        m=re.search(pat,low)
        if m:result["intent"]=intent
        if intent=="REMOVE_SOURCE" and m and m.group(2):result["params"]["reference_number"]=int(m.group(2))
    if result["intent"]=="REMOVE_SOURCE" and not result["params"].get("reference_number"):
        m=re.search(r"\[(\d+)\]",low)
        if m:result["params"]["reference_number"]=int(m.group(1))
    dissatisfaction=bool(re.search(r"\b(i (?:do not|don't|dont) like|not happy with|sounds? (?:too )?(?:ai[- ]generated|generic|unnatural|robotic)|looks? (?:so |too )?(?:ai[- ]generated|generic|unnatural|robotic)|reads? (?:too )?(?:ai[- ]generated|generic|unnatural|robotic)|does not sound|doesn't sound)\b",low))
    if result["intent"]=="UNKNOWN" and (dissatisfaction or force_edit or (result.get("target_kind") and not msg.endswith("?"))):result["intent"]="REWRITE"
    if result["intent"]=="UNKNOWN" and msg.endswith("?") and not force_edit:
        result["intent"]="QUESTION";return result
    if result["intent"]=="UNKNOWN":
        try:
            out=ask_llm("Edit interpretation","Classify edit as UNDO, SHOW, REMOVE_SOURCE, SHORTEN, EXPAND, REWRITE, TONE, ADD_MORE or UNKNOWN. Resolve only explicit section references. Return JSON {intent,target_sections,instruction,params,needs_clarification,clarifying_question}.",json.dumps({"message":msg,"headings":[s["heading"] for s in sections],"session_context":build_context(session)},ensure_ascii=False),"fast",300,0,True)
            result.update(intent=out.get("intent","UNKNOWN"),instruction=out.get("instruction",msg),params=out.get("params",{}),needs_clarification=out.get("needs_clarification",False),clarifying_question=out.get("clarifying_question",""))
            mentioned=[str(x).lower() for x in out.get("target_sections",[])]
            model_targets=list(dict.fromkeys(target for name in mentioned for target in _resolve_section_targets(name,sections)))
            if not result["target_section_ids"]:result["target_section_ids"]=model_targets
            if result["target_section_ids"] or result["target_kind"]:
                result["needs_clarification"]=False;result["clarifying_question"]=""
        except Exception:result["needs_clarification"]=True;result["clarifying_question"]="Which section would you like me to edit?"
    if not result["target_kind"] and not result["target_section_ids"] and result["intent"] not in ("UNDO","SHOW","REMOVE_SOURCE","ADD_MORE"):
        target_kind,targets=_targets_in_text(msg,sections)
        if target_kind=="abstract":result["target_kind"]="abstract"
        elif targets:result.update(target_kind="section",target_section_ids=targets)
    if result["intent"] not in ("UNDO","SHOW","REMOVE_SOURCE","ADD_MORE") and not result["target_kind"] and not result["target_section_ids"]:
        if not result["target_section_ids"] and len(sections)==1:result["target_section_ids"]=[sections[0]["section_id"]]
        elif not result["target_section_ids"]:
            result["needs_clarification"]=True
            named=[s.get("heading") for s in sections if any(_canonical_target_name(word) in _canonical_target_name(s.get("heading")) for word in re.findall(r"[\w-]+",msg))]
            result["clarifying_question"]=("I found more than one matching section: "+", ".join(named[:4])+". Which one should I change?") if named else "Which section should I change?"
    if result["intent"]=="ADD_MORE" and not result["target_section_ids"]:
        for s in sections:
            if s["heading"].lower() in low or any(t in low for t in key_terms(s["heading"])):result["target_section_ids"].append(s["section_id"])
        if not result["target_section_ids"] and len(sections)==1:result["target_section_ids"]=[sections[0]["section_id"]]
        if not result["target_section_ids"]:result["needs_clarification"]=True;result["clarifying_question"]="Which section should use the new evidence?"
    if re.search(r"\b(add that|include that|state that|say that)\b",low):
        phrase=re.split(r"\b(?:add that|include that|state that|say that)\b",msg,flags=re.I, maxsplit=1)[-1].strip(" .")
        known=normalize(" ".join(c.get("text","") for c in session.get("claims",[]) if c.get("validation",{}).get("verdict")=="supported"))
        if phrase and normalize(phrase) not in known:result.update(intent="REFUSE_UNSOURCED",needs_clarification=False,clarifying_question="New facts need a source. I can search for evidence with ADD_MORE.")
    if re.search(r"\b(add|include|say)\b.*\b\d+\s*%",low) and not any(normalize(m.group()) in normalize(" ".join(c.get("text","") for c in session.get("claims",[]))) for m in re.finditer(r"\d+\s*%",low)):
        result.update(intent="REFUSE_UNSOURCED",needs_clarification=False,clarifying_question="New facts need a source. I can search for evidence with ADD_MORE.")
    return result

def _refresh_paper_abstract(session):
    paper=session.get("paper") or {}
    active_claims=ClaimStore(session.get("claims",[])).usable_claims()
    selected=[s for s in session.get("sources",[]) if s.get("status")=="selected"]
    paper.setdefault("meta",{}).setdefault("counts",{}).update({"sources":len(selected),"claims":len(active_claims)})
    paper["abstract"]=write_abstract(session["topic"],paper.get("sections",[]),active_claims,selected,paper.get("limited_evidence",False),session.get("settings"))

def execute_edit(request,session):
    intent=request.get("intent");paper=session.get("paper") or {};sections=paper.get("sections",[])
    if request.get("needs_clarification"):return {"applied":False,"message":request.get("clarifying_question"),"changed_section_ids":[],"warnings":[],"new_versions":[]}
    if intent=="UNDO":return undo_last_edit(session)
    if intent=="SHOW":
        what=request.get("params",{}).get("what","summary");report=session.get("report") or build_report(session)
        if what=="sources":data=[{k:s.get(k) for k in ("source_id","title","year","source_type","status","reject_reason","relevance","credibility")} for s in session.get("sources",[])]
        elif what=="references":data=paper.get("references",[])
        elif what=="claims":
            target=set(request.get("target_section_ids",[]));used={cid for sec in sections if not target or sec["section_id"] in target for sent in sec.get("sentences",[]) for cid in sent.get("claim_ids",[])};data=[c for c in session.get("claims",[]) if not used or c.get("claim_id") in used]
        elif what=="sentence":
            row=request.get("params",{}).get("row")
            data=next((x for x in report.get("sentence_table",[]) if str(row) in (x.get("sentence_id"),str(x.get("sentence_id","")).split("-")[-1])),None)
        else:data=report.get("summary",{})
        return {"applied":False,"message":json.dumps(data,ensure_ascii=False,indent=2),"changed_section_ids":[],"warnings":[],"new_versions":[]}
    if intent=="QUESTION":return {"applied":False,"message":"Question answering about the paper is outside this version. Try SHOW sources, SHOW references, SHOW claims, or SHOW sentence 2.","changed_section_ids":[],"warnings":[],"new_versions":[]}
    if intent=="REFUSE_UNSOURCED":return {"applied":False,"message":request["clarifying_question"],"changed_section_ids":[],"warnings":[],"new_versions":[]}
    if request.get("target_kind")=="abstract":
        previous_abstract=paper.get("abstract","");previous_meta=copy.deepcopy(paper.get("meta",{}))
        guidance=request.get("instruction") or request.get("raw_message","")
        try:
            revised=write_abstract(session.get("topic",""),sections,ClaimStore(session.get("claims",[])).usable_claims(),[s for s in session.get("sources",[]) if s.get("status")=="selected"],paper.get("limited_evidence",False),session.get("settings"),"User revision guidance: "+guidance+". Revise the existing abstract rather than introducing claims. Preserve all supported facts and review scope.")
            if not revised.strip():raise StageError("The abstract writer returned empty text.")
            paper["abstract"]=revised
            session.setdefault("edit_records",[]).append({"edit_id":uuid.uuid4().hex[:8],"intent":intent,"changed_section_ids":["abstract"],"previous_versions":{},"previous_sections":{},"previous_abstract":previous_abstract,"previous_meta":previous_meta,"previous_section_order":[x.get("section_id") for x in sections]})
            session["markdown"]=render_markdown(paper);session["report"]=build_report(session);update_edit_log(session,"Revised abstract");save_state(session)
            return {"applied":True,"message":"I revised the abstract using your requested direction while keeping it grounded in the paper’s supported findings.","changed_section_ids":["abstract"],"warnings":[],"new_versions":[]}
        except Exception as exc:
            paper["abstract"]=previous_abstract;paper["meta"]=previous_meta
            return {"applied":False,"message":f"I couldn’t safely revise the abstract, so it remains unchanged. {exc}","changed_section_ids":[],"warnings":[str(exc)],"new_versions":[]}
    if intent=="REMOVE_SOURCE":
        params=request.get("params",{});num=params.get("reference_number")
        if not num:
            m=re.search(r"\bsource\s*(\d+)\b",request.get("raw_message",""),re.I);num=int(m.group(1)) if m else None
        ref=next((r for r in paper.get("references",[]) if r.get("number")==num),None)
        if not ref:return {"applied":False,"message":"Give a current reference number, for example ‘remove source 2’.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        source=next((s for s in session.get("sources",[]) if s.get("source_id")==ref["source_id"]),None)
        active=[s for s in session.get("sources",[]) if s.get("status")=="selected"]
        if not source or len(active)<=1:return {"applied":False,"message":"The last remaining source cannot be removed.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        ids={c["claim_id"] for c in session.get("claims",[]) if c.get("source_id")==source["source_id"] and c.get("status")=="active"}
        affected=[sec for sec in sections if any(cid in ids for sent in sec.get("sentences",[]) for cid in sent.get("claim_ids",[]))]
        factual=[sent for sec in sections for sent in sec.get("sentences",[]) if sent.get("kind")!="connective"]
        relying=sum(any(cid in ids for cid in sent.get("claim_ids",[])) for sec in sections for sent in sec.get("sentences",[]) if sent.get("kind")!="connective")
        if factual and relying/len(factual)>.4 and not params.get("confirmed"):
            session["pending_edit"]={**request,"params":{**params,"confirmed":True}};save_state(session)
            return {"applied":False,"message":f"This source supports {relying} of {len(factual)} factual sentences. Type yes to confirm removal.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        changed=[];previous={};previous_sections={};previous_order=[x["section_id"] for x in sections];dropped=[];status_changes=[{"kind":"sources","key":"source_id","id":source["source_id"],"field":"status","old":source.get("status") }]
        previous_abstract=paper.get("abstract");previous_meta=copy.deepcopy(paper.get("meta",{}))
        for c in session.get("claims",[]):
            if c.get("source_id")==source["source_id"]:
                status_changes.append({"kind":"claims","key":"claim_id","id":c["claim_id"],"field":"status","old":c.get("status")});c["status"]="removed"
        source["status"]="removed_by_user"
        usable={c["claim_id"]:c for c in ClaimStore(session.get("claims",[])).usable_claims()}
        for sec in list(sections):
            if sec not in affected:continue
            remaining=list(dict.fromkeys(cid for sent in sec.get("sentences",[]) for cid in sent.get("claim_ids",[]) if cid in usable))
            previous[sec["section_id"]]=sec.get("version",1);previous_sections[sec["section_id"]]=sec.copy()
            if len(remaining)<2 and len(sections)>1:
                sections.remove(sec);changed.append(sec["section_id"]);dropped.append(sec["heading"]);continue
            sec_input={"section_id":sec["section_id"],"heading":sec["heading"],"purpose":sec.get("purpose",sec["heading"]),"target_words":max(60,sec.get("word_count",120)),"claim_ids":remaining}
            draft=write_section(session["topic"],sec_input,[usable[x] for x in remaining],"",f"Rebuild after removing source {source['source_id']}.",session["settings"])
            draft["version"]=sec.get("version",1)+1;draft["reason"]="source_removed";pos=next(i for i,x in enumerate(sections) if x["section_id"]==sec["section_id"]);sections[pos]=draft;session.setdefault("versions",{}).setdefault(sec["section_id"],[]).append(draft);changed.append(sec["section_id"])
        _refresh_paper_abstract(session)
        session.setdefault("edit_records",[]).append({"edit_id":uuid.uuid4().hex[:8],"intent":intent,"changed_section_ids":changed,"previous_versions":previous,"previous_sections":previous_sections,"previous_section_order":previous_order,"previous_abstract":previous_abstract,"previous_meta":previous_meta,"status_changes":status_changes})
        number_references(paper);session["markdown"]=render_markdown(paper);session["report"]=build_report(session);update_edit_log(session,f"Removed source {source['source_id']}");save_state(session)
        suffix=(" Dropped sections with fewer than two remaining claims: "+", ".join(dropped)+".") if dropped else ""
        return {"applied":True,"message":f"Removed source {source['source_id']} and rebuilt affected sections.{suffix}","changed_section_ids":changed,"warnings":[],"new_versions":[]}
    if intent=="ADD_MORE":
        snapshot=copy.deepcopy(session)
        topic=request.get("params",{}).get("topic") or re.sub(r"^.*?\b(?:about|on|for)\b\s*","",request.get("raw_message",""),flags=re.I).strip()
        targets=request.get("target_section_ids") or []
        if not topic or not targets:return {"applied":False,"message":"Tell me what evidence to find and which section should use it.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        if request.get("params",{}).get("confirmed") is not True and session.get("token_usage",{}).get("total",0)+50000>session["settings"]["DAILY_TOKEN_LIMIT"]:
            session["pending_edit"]={**request,"params":{**request.get("params",{}),"topic":topic,"confirmed":True}};save_state(session)
            return {"applied":False,"message":"This search may use 15,000–25,000 tokens. Type yes to continue.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        try:
            new_sources=search_sources(topic,session["settings"]);new_sources=filter_relevance(topic,new_sources,session["settings"]);selected,_=select_sources(new_sources,session["settings"]);selected=selected[:3]
            known_doi={s.get("doi") for s in session.get("sources",[]) if s.get("doi")};known_title={title_key(s.get("title")) for s in session.get("sources",[])};selected=[s for s in selected if (not s.get("doi") or s["doi"] not in known_doi) and title_key(s.get("title")) not in known_title]
            offset=max([int(s["source_id"][1:]) for s in session.get("sources",[]) if re.fullmatch(r"S\d+",s.get("source_id",""))] or [0])
            for i,s in enumerate(selected,offset+1):s["source_id"]=new_id("S",i)
            selected,_=extract_for_selected(selected,[],session["settings"],topic);new_claims=extract_all_claims(topic,selected,session["settings"])
            co={s["source_id"]:s for s in selected};new_claims,vr=validate_claims(new_claims,co,session["settings"])
            if not any(c["validation"].get("verdict")=="supported" for c in new_claims):return {"applied":False,"message":"No validated claims were found; the paper was left unchanged.","changed_section_ids":[],"warnings":[],"new_versions":[]}
            oldids={c["claim_id"] for c in session.get("claims",[])}
            for i,c in enumerate(new_claims,1):c["claim_id"]=new_id("C",len(oldids)+i)
            previous_selected_ids=list(session.get("selected_ids",[]));previous_abstract=paper.get("abstract");previous_meta=copy.deepcopy(paper.get("meta",{}));session["sources"].extend(selected);session["claims"].extend(new_claims);paper.setdefault("sources",[]).extend(selected);session.setdefault("selected_ids",[]).extend(x["source_id"] for x in selected)
            sec=next((x for x in sections if x["section_id"] in targets),None)
            allclaims=ClaimStore(session["claims"]).usable_claims();by={c["claim_id"]:c for c in allclaims}
            assigned=list(dict.fromkeys([cid for sent in sec["sentences"] for cid in sent.get("claim_ids",[])]+[c["claim_id"] for c in new_claims if c["validation"].get("verdict")=="supported"]))
            inp={"section_id":sec["section_id"],"heading":sec["heading"],"purpose":sec.get("purpose",sec["heading"]),"target_words":min(session["settings"]["SECTION_MAX_WORDS"],sec.get("word_count",120)+120),"claim_ids":assigned}
            draft=write_section(session["topic"],inp,[by[x] for x in assigned if x in by],"",f"Add relevant evidence about {topic}.",session["settings"]);old=sec.copy();draft["version"]=old.get("version",1)+1;draft["reason"]="user_edit";sections[sections.index(sec)]=draft
            session.setdefault("versions",{}).setdefault(sec["section_id"],[]).append(draft)
            _refresh_paper_abstract(session)
            status_changes=[{"kind":"sources","key":"source_id","id":x["source_id"],"field":"status","old":"removed_by_user"} for x in selected]
            status_changes += [{"kind":"claims","key":"claim_id","id":x["claim_id"],"field":"status","old":"removed"} for x in new_claims]
            session.setdefault("edit_records",[]).append({"edit_id":uuid.uuid4().hex[:8],"intent":intent,"changed_section_ids":[sec["section_id"]],"previous_versions":{sec["section_id"]:old.get("version",1)},"status_changes":status_changes,"previous_selected_ids":previous_selected_ids,"previous_abstract":previous_abstract,"previous_meta":previous_meta,"previous_section_order":[x["section_id"] for x in sections]});number_references(paper);session["markdown"]=render_markdown(paper);session["report"]=build_report(session);update_edit_log(session,f"Added evidence about {topic}");save_state(session)
            return {"applied":True,"message":f"Added {len(new_claims)} claims, with {vr['counts'].get('supported',0)} validated, and updated {sec['heading']}.","changed_section_ids":[sec["section_id"]],"warnings":[],"new_versions":[draft]}
        except Exception as e:
            session.clear();session.update(snapshot);core.bind_session(session)
            return {"applied":False,"message":f"Could not add evidence: {e}. The paper was left unchanged.","changed_section_ids":[],"warnings":[str(e)],"new_versions":[]}
    targets=request.get("target_section_ids") or [];store=ClaimStore(session.get("claims",[]));by={c["claim_id"]:c for c in store.usable_claims()};changed=[];new=[]
    previous_versions={};previous_sections={}
    for idx,sec in enumerate(sections):
        if sec["section_id"] not in targets:continue
        previous_versions[sec["section_id"]]=sec.get("version",1);previous_sections[sec["section_id"]]=sec.copy()
        sec["claim_ids"]=list(dict.fromkeys(cid for sent in sec.get("sentences",[]) for cid in sent.get("claim_ids",[]) if cid in by))
        claims=[by[x] for x in sec["claim_ids"]]
        instruction=request.get("instruction","")
        if intent=="SHORTEN":sec["target_words"]=max(60,int(sec.get("word_count",100)*.6))
        if intent=="EXPAND":
            already={cid for x in sections for sent in x.get("sentences",[]) for cid in sent.get("claim_ids",[])}
            terms=set(key_terms(sec.get("heading","")+" "+sec.get("purpose","")))
            unused=[c for c in store.usable_claims() if c["claim_id"] not in already and (not terms or any(t in normalize(c["text"]) for t in terms))]
            unused=sorted(unused,key=lambda c:(len(c.get("corroborated_by",[])),c.get("source_id")),reverse=True)[:5]
            if not unused:return {"applied":False,"message":"No unused validated claims fit this section. Try ADD_MORE to search for evidence.","changed_section_ids":[],"warnings":[],"new_versions":[]}
            claims=list({c["claim_id"]:c for c in claims+unused}.values());sec["claim_ids"]=list({c["claim_id"]:c for c in claims}.keys());sec["target_words"]=min(session["settings"]["SECTION_MAX_WORDS"],int(sec.get("word_count",120)*1.5))
        draft=write_section(session["topic"],sec,claims,"",instruction,session["settings"]);issues=[x for x in check_section(draft,by,sec.get("target_words"),session["settings"]) if x["severity"]=="block"]
        if issues:continue
        old=sections[idx];draft["version"]=old.get("version",1)+1;draft["reason"]="user_edit";session.setdefault("versions",{}).setdefault(sec["section_id"],[]).append(draft);session["versions"][sec["section_id"]]=session["versions"][sec["section_id"]][-session["settings"]["MAX_VERSIONS_PER_SECTION"]:];sections[idx]=draft;changed.append(sec["section_id"]);new.append(draft)
    if changed:
        previous_abstract=paper.get("abstract");previous_meta=copy.deepcopy(paper.get("meta",{}))
        try:_refresh_paper_abstract(session)
        except Exception as exc:warn(f"Abstract refresh after edit failed ({type(exc).__name__}); previous abstract retained.")
        session.setdefault("edit_records",[]).append({"edit_id":uuid.uuid4().hex[:8],"intent":intent,"changed_section_ids":changed,"previous_versions":previous_versions,"previous_sections":previous_sections,"previous_abstract":previous_abstract,"previous_meta":previous_meta,"previous_section_order":[x["section_id"] for x in sections]})
        update_edit_log(session,f"{intent.title()} {', '.join(changed)}");number_references(paper);session["markdown"]=render_markdown(paper);session["report"]=build_report(session);save_state(session)
    return {"applied":bool(changed),"message":"Edit applied." if changed else "The edit did not pass the paper checks; the previous version was kept.","changed_section_ids":changed,"warnings":[],"new_versions":new}
def edit(message,session,force_edit=False):
    append_message(session,"user",message)
    pending_clarification=session.pop("pending_clarification",None)
    if str(message).strip().lower() in ("cancel","never mind","nevermind") and pending_clarification:
        result={"applied":False,"message":"Okay, I cancelled that edit. The paper is unchanged.","changed_section_ids":[],"warnings":[],"new_versions":[]}
        append_message(session,"assistant",result["message"],"CANCEL",result);return result
    if str(message).strip().lower() in ("undo","revert","go back"):
        pending_clarification=None
    if str(message).strip().lower()=="yes" and session.get("pending_edit"):
        req=session.pop("pending_edit");req.setdefault("params",{})["confirmed"]=True
    elif pending_clarification:
        req=copy.deepcopy(pending_clarification.get("request",{}))
        target_kind,targets=_targets_in_text(message,session.get("paper",{}).get("sections",[]))
        if target_kind=="abstract":req["target_kind"]="abstract";req["target_section_ids"]=[]
        elif targets:req["target_kind"]="section";req["target_section_ids"]=targets
        else:
            guidance=str(message).strip()
            req["instruction"]=(str(req.get("instruction","")).strip()+". "+guidance).strip(" .")
            target_kind,targets=_targets_in_text(req["instruction"],session.get("paper",{}).get("sections",[]))
            if target_kind=="abstract":req["target_kind"]="abstract";req["target_section_ids"]=[]
            elif targets:req["target_kind"]="section";req["target_section_ids"]=targets
        req["needs_clarification"]=False;req["clarifying_question"]=""
        if not req.get("target_kind") and not req.get("target_section_ids"):
            req["needs_clarification"]=True
            names=[s.get("heading") for s in session.get("paper",{}).get("sections",[]) if any(_canonical_target_name(word) in _canonical_target_name(s.get("heading")) for word in re.findall(r"[\w-]+",str(message)))]
            req["clarifying_question"]=("That could refer to more than one section: "+", ".join(names[:4])+". Please specify the full heading, or cancel.") if names else "I still need a section name, such as Abstract or Conclusion. You can also cancel."
    else:req=interpret_edit(message,session,force_edit=force_edit)
    if req.get("needs_clarification"):
        session["pending_clarification"]={"request":copy.deepcopy(req),"created_at":dt.datetime.now(dt.timezone.utc).isoformat()}
    else:session.pop("pending_clarification",None)
    result=execute_edit(req,session);append_message(session,"assistant",result.get("message",""),req.get("intent"),result);return result
def chat_loop(session):
    while True:
        msg=input("Edit (or 'done'): ").strip()
        if msg.lower()=="done":break
        print(edit(msg,session).get("message"))

def evaluate(topics=None,settings=None):
    import random
    if topics is None:
        from tests.sample_topics import SAMPLE_TOPICS
        topics=list(SAMPLE_TOPICS)+["microplastic filtration in wastewater treatment plants", "AI research"]
    rows=[]
    for topic in topics:
        s=run_pipeline(topic,settings, resume=False);paper=s.get("paper") or {};claims=s.get("claims",[])
        sentences=[x for sec in paper.get("sections",[]) for x in sec.get("sentences",[]) if x.get("kind")!="connective"]
        invalid_numbers=sum(any(n not in {num for cid in x.get("claim_ids",[]) for c in claims if c["claim_id"]==cid for num in c.get("numbers",[])} for n in extract_numbers(x.get("text",""))) for x in sentences)
        citations=sum(bool(x.get("citation_numbers")) for x in sentences)
        srcids={x.get("source_id") for x in paper.get("references",[])};unused=sum(not any(c.get("source_id")==sid and any(c["claim_id"] in x.get("claim_ids",[]) for sec in paper.get("sections",[]) for x in sec.get("sentences",[])) for c in claims) for sid in srcids)
        creds=[x.get("credibility",{}).get("score",0) for x in s.get("sources",[]) if x.get("status")=="selected"]
        cmap={c.get("claim_id"):c for c in claims};smap={z.get("source_id"):z for z in s.get("sources",[])}
        audit_pool=[{"sentence_id":x.get("sentence_id"),"sentence":x.get("text"),"claim_ids":x.get("claim_ids",[]),"evidence_quotes":[cmap[cid].get("evidence_quote") for cid in x.get("claim_ids",[]) if cid in cmap],"source_ids":[cmap[cid].get("source_id") for cid in x.get("claim_ids",[]) if cid in cmap],"source_urls":[smap.get(cmap[cid].get("source_id"),{}).get("text_url") or smap.get(cmap[cid].get("source_id"),{}).get("url") for cid in x.get("claim_ids",[]) if cid in cmap],"audit_result":"pending_manual_review"} for x in sentences]
        random.shuffle(audit_pool)
        doi_refs=[r for r in paper.get("references",[]) if any(x.get("source_id")==r.get("source_id") and x.get("doi") for x in s.get("sources",[]))]
        srcmap={x.get("source_id"):x for x in s.get("sources",[])};doi_ok=sum(srcmap.get(r.get("source_id"),{}).get("doi_resolves") is True for r in doi_refs)
        rows.append({"topic":topic,"sources_selected":len(s.get("selected_ids",[])),"average_credibility":sum(creds)/len(creds) if creds else 0,"claims_extracted":len(claims),"claim_support_rate":(s.get("validation_report") or {}).get("support_rate",0),"claim_rejection_reasons":(s.get("validation_report") or {}).get("reasons",{}),"factual_sentences_with_citation_percent":100*citations/max(1,len(sentences)),"uncited_references":unused,"doi_resolution_percent":100*doi_ok/max(1,len(doi_refs)),"numbers_outside_claims":invalid_numbers,"manual_audit_sample":audit_pool[:10],"runtime":s.get("elapsed_seconds"),"tokens_used":s.get("token_usage",{}).get("total",0),"stage_status":s.get("stage_status")})
        print(f"{topic}: sources={rows[-1]['sources_selected']}, support={rows[-1]['claim_support_rate']:.0%}, cited sentences={rows[-1]['factual_sentences_with_citation_percent']:.0f}%, tokens={rows[-1]['tokens_used']}")
    path=Path(settings["STATE_DIR"] if settings else SETTINGS["STATE_DIR"])/"evaluation.json";path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(rows,indent=2),encoding="utf-8");return rows
