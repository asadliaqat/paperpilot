import { useEffect, useRef, useState } from "react";
import { apiRequest } from "./api.js";
import { loadSavedPaper } from "./paper.js";

function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><svg viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="currentColor"/><path d="M9 6.5h7.8c5.3 0 8.6 3 8.6 7.8s-3.3 7.8-8.6 7.8h-3.2v4.1H9V6.5Zm4.6 4v7.6h3.1c2.7 0 4.1-1.3 4.1-3.8s-1.4-3.8-4.1-3.8h-3.1Z" fill="white"/><circle cx="22.4" cy="25.8" r="2.1" fill="white"/></svg></span>;
}

function BrandWordmark({ className = "", alt = "PaperPilot" }) {
  return <span className={`brand-wordmark-window ${className}`}>
    <img className="brand-wordmark-art" src="/branding/paperpilot-wordmark-source.png" alt={alt} />
  </span>;
}

function BrandLockup({ className = "" }) {
  return <span className={`brand-lockup ${className}`} aria-label="PaperPilot">
    <BrandWordmark />
  </span>;
}

function renderInlineMarkdown(text, keyPrefix) {
  const tokenPattern = /(\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*\*(.+?)\*\*|__(.+?)__|\*(?!\s)(.+?)\*|_(?!\s)(.+?)_|`([^`]+)`)/g;
  const nodes = [];
  let cursor = 0;
  let match;
  let index = 0;
  while ((match = tokenPattern.exec(text)) !== null) {
    if (match.index > cursor) nodes.push(text.slice(cursor, match.index));
    const key = `${keyPrefix}-${index++}`;
    if (match[2]) nodes.push(<a key={key} href={match[3]} target="_blank" rel="noopener noreferrer">{match[2]}</a>);
    else if (match[4] || match[5]) nodes.push(<strong key={key}>{match[4] || match[5]}</strong>);
    else if (match[6] || match[7]) nodes.push(<em key={key}>{match[6] || match[7]}</em>);
    else nodes.push(<code key={key}>{match[8]}</code>);
    cursor = tokenPattern.lastIndex;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

function MessageContent({ content }) {
  const blocks = [];
  let paragraph = [];
  let list = null;
  let quote = [];
  let code = null;
  const flushParagraph = () => {
    if (!paragraph.length) return;
    const text = paragraph.join(" ").trim();
    const heading = text.match(/^\*\*(.+)\*\*$/);
    blocks.push(heading ? { type: "heading", text: heading[1] } : { type: "paragraph", text });
    paragraph = [];
  };
  const flushList = () => { if (list) blocks.push(list); list = null; };
  const flushQuote = () => { if (quote.length) blocks.push({ type: "quote", text: quote.join(" ") }); quote = []; };

  for (const line of String(content || "").replace(/\r\n?/g, "\n").split("\n")) {
    if (/^\s*```/.test(line)) {
      flushParagraph(); flushList(); flushQuote();
      if (code === null) code = [];
      else { blocks.push({ type: "code", text: code.join("\n") }); code = null; }
      continue;
    }
    if (code !== null) { code.push(line); continue; }
    const trimmed = line.trim();
    if (!trimmed) { flushParagraph(); flushList(); flushQuote(); continue; }
    const heading = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      flushParagraph(); flushList(); flushQuote();
      blocks.push({ type: "heading", text: heading[2] });
      continue;
    }
    if (/^>\s?/.test(trimmed)) {
      flushParagraph(); flushList();
      quote.push(trimmed.replace(/^>\s?/, ""));
      continue;
    }
    flushQuote();
    const numbered = trimmed.match(/^(\d+)[.)]\s+(.+)$/);
    const bulleted = trimmed.match(/^[-+*]\s+(.+)$/);
    if (numbered || bulleted) {
      flushParagraph();
      const type = numbered ? "ordered" : "unordered";
      if (list && list.type !== type) flushList();
      if (!list) list = { type, start: numbered ? Number(numbered[1]) : 1, items: [] };
      list.items.push(numbered ? numbered[2] : bulleted[1]);
      continue;
    }
    if (list) list.items[list.items.length - 1] += ` ${trimmed}`;
    else paragraph.push(trimmed);
  }
  flushParagraph(); flushList(); flushQuote();
  if (code !== null) blocks.push({ type: "code", text: code.join("\n") });

  return <div className="message-markdown">{blocks.map((block, index) => {
    const key = `block-${index}`;
    if (block.type === "heading") return <h3 key={key}>{renderInlineMarkdown(block.text, key)}</h3>;
    if (block.type === "ordered" || block.type === "unordered") {
      const ListTag = block.type === "ordered" ? "ol" : "ul";
      return <ListTag key={key} start={block.type === "ordered" && block.start !== 1 ? block.start : undefined}>{block.items.map((item, itemIndex) => <li key={`${key}-${itemIndex}`}>{renderInlineMarkdown(item, `${key}-${itemIndex}`)}</li>)}</ListTag>;
    }
    if (block.type === "quote") return <blockquote key={key}>{renderInlineMarkdown(block.text, key)}</blockquote>;
    if (block.type === "code") return <pre key={key}><code>{block.text}</code></pre>;
    return <p key={key}>{renderInlineMarkdown(block.text, key)}</p>;
  })}</div>;
}

const FOLLOWUP_ACTIONS = [
  { value: "auto", label: "Ask or edit", description: "Ask a question or request a change." },
  { value: "question", label: "Ask about paper", description: "Get an answer grounded in this paper." },
  { value: "edit", label: "Revise draft", description: "Improve or rewrite part of the draft." },
  { value: "add_evidence", label: "Add evidence", description: "Find more sources for your research." },
  { value: "undo", label: "Undo", description: "Revert the latest draft revision." },
];

function FollowupActionMenu({ value, onChange, disabled }) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(Math.max(0, FOLLOWUP_ACTIONS.findIndex((action) => action.value === value)));
  const root = useRef(null);
  const trigger = useRef(null);
  const optionRefs = useRef([]);
  const selected = FOLLOWUP_ACTIONS.find((action) => action.value === value) || FOLLOWUP_ACTIONS[0];
  const menuId = "followup-action-menu";

  useEffect(() => {
    if (!open) return undefined;
    const selectedIndex = Math.max(0, FOLLOWUP_ACTIONS.findIndex((action) => action.value === value));
    setActiveIndex(selectedIndex);
    requestAnimationFrame(() => optionRefs.current[selectedIndex]?.focus());
    const dismissOutside = (event) => { if (!root.current?.contains(event.target)) setOpen(false); };
    document.addEventListener("pointerdown", dismissOutside);
    return () => document.removeEventListener("pointerdown", dismissOutside);
  }, [open, value]);

  function closeMenu(restoreFocus = false) {
    setOpen(false);
    if (restoreFocus) requestAnimationFrame(() => trigger.current?.focus());
  }

  function moveActive(index) {
    const next = (index + FOLLOWUP_ACTIONS.length) % FOLLOWUP_ACTIONS.length;
    setActiveIndex(next);
    optionRefs.current[next]?.focus();
  }

  function handleMenuKeyDown(event, index) {
    if (event.key === "ArrowDown") { event.preventDefault(); moveActive(index + 1); }
    else if (event.key === "ArrowUp") { event.preventDefault(); moveActive(index - 1); }
    else if (event.key === "Home") { event.preventDefault(); moveActive(0); }
    else if (event.key === "End") { event.preventDefault(); moveActive(FOLLOWUP_ACTIONS.length - 1); }
    else if (event.key === "Escape") { event.preventDefault(); closeMenu(true); }
    else if (event.key === "Tab") closeMenu();
  }

  function choose(action) {
    onChange(action.value);
    closeMenu(true);
  }

  return <div className="followup-action-shell" ref={root}>
    <button ref={trigger} type="button" className="followup-action-trigger" aria-label={`Message action: ${selected.label}`} aria-haspopup="listbox" aria-expanded={open} aria-controls={menuId} disabled={disabled} onClick={() => setOpen((current) => !current)} onKeyDown={(event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setOpen(true); }
      else if (event.key === "Escape" && open) closeMenu();
    }}>
      <span>{selected.label}</span><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5.5 7.5 4.5 4 4.5-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"/></svg>
    </button>
    {open && <div className="followup-action-popover" id={menuId} role="listbox" aria-label="Choose how PaperPilot should respond">
      <div className="followup-action-heading">Choose an action</div>
      {FOLLOWUP_ACTIONS.map((action, index) => <button key={action.value} ref={(element) => { optionRefs.current[index] = element; }} type="button" role="option" aria-selected={value === action.value} tabIndex={activeIndex === index ? 0 : -1} className={`followup-action-option${value === action.value ? " selected" : ""}`} onClick={() => choose(action)} onFocus={() => setActiveIndex(index)} onKeyDown={(event) => handleMenuKeyDown(event, index)}>
        <span className="followup-action-copy"><strong>{action.label}</strong><small>{action.description}</small></span>
        {value === action.value && <svg className="followup-action-check" viewBox="0 0 20 20" aria-hidden="true"><path d="m4.5 10.3 3.6 3.4 7.4-7.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/></svg>}
      </button>)}
    </div>}
  </div>;
}

function EyeIcon({ hidden }) {
  return hidden ? <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M3 3l18 18M10.6 10.7a2 2 0 0 0 2.7 2.7M9.9 5.2A10.8 10.8 0 0 1 12 5c5.2 0 8.6 4.7 9.5 6.2a1.5 1.5 0 0 1 0 1.6 15 15 0 0 1-3.1 3.5M6.2 6.3a15.4 15.4 0 0 0-3.7 4.9 1.5 1.5 0 0 0 0 1.6C3.4 14.3 6.8 19 12 19c.8 0 1.6-.1 2.3-.3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"/></svg> : <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M2.8 12s3.3-6.3 9.2-6.3S21.2 12 21.2 12 17.9 18.3 12 18.3 2.8 12 2.8 12Z" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round"/><circle cx="12" cy="12" r="2.7" stroke="currentColor" strokeWidth="1.7"/></svg>;
}

function PasswordField({ id, label, value, onChange, error, autoComplete }) {
  const [visible, setVisible] = useState(false);
  return <div className="field-group"><label htmlFor={id}>{label}</label><div className={`password-wrap${error ? " has-error" : ""}`}><input id={id} type={visible ? "text" : "password"} value={value} onChange={onChange} autoComplete={autoComplete} aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-error` : undefined} required/><button className="visibility-button" type="button" onClick={() => setVisible((current) => !current)} aria-label={visible ? "Hide password" : "Show password"}><EyeIcon hidden={visible}/></button></div>{error && <p className="field-error" id={`${id}-error`}>{error}</p>}</div>;
}

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errors, setErrors] = useState({});
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const isSignup = mode === "signup";

  function switchMode(next) { setMode(next); setErrors({}); setNotice(""); setPassword(""); setConfirmPassword(""); }

  async function submit(event) {
    event.preventDefault();
    const next = {};
    const normalizedEmail = email.trim();
    if (!normalizedEmail) next.email = "Enter your email address.";
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) next.email = "Enter a valid email address.";
    if (!password) next.password = "Enter your password.";
    else if (isSignup && password.length < 8) next.password = "Use at least 8 characters.";
    if (isSignup && confirmPassword !== password) next.confirmPassword = "The passwords don’t match.";
    setErrors(next); setNotice("");
    if (Object.keys(next).length) return;
    setBusy(true);
    try {
      const result = await apiRequest(`/auth/${isSignup ? "signup" : "login"}`, { method: "POST", body: JSON.stringify({ email: normalizedEmail, password }) });
      onAuthenticated(result.user);
    } catch (error) {
      if (error.status === 409) setErrors({ email: "An account with this email already exists." });
      else if (error.status === 401) setNotice("Email or password is incorrect.");
      else setNotice(error.message || "Account access is unavailable. Try again.");
    } finally { setBusy(false); }
  }

  return <main className="auth-page"><header className="site-header"><a className="brand-home" href="/" aria-label="PaperPilot home"><BrandLockup/></a></header><section className="auth-card" key={mode} aria-labelledby="form-title"><div className="welcome-label">Research workspace</div><h1 id="form-title">{isSignup ? "Create your account" : "Sign in"}</h1><p className="form-subtitle">{isSignup ? "Set up an account to keep your research in one place." : "Continue to your PaperPilot workspace."}</p><form onSubmit={submit} noValidate><div className="field-group"><label htmlFor="email">Email address</label><input id="email" className={errors.email ? "has-error" : ""} type="email" inputMode="email" autoComplete="email" placeholder="name@example.com" value={email} onChange={(event) => setEmail(event.target.value)} aria-invalid={Boolean(errors.email)} aria-describedby={errors.email ? "email-error" : undefined} required/>{errors.email && <p className="field-error" id="email-error">{errors.email}</p>}</div><PasswordField id="password" label="Password" value={password} onChange={(event) => setPassword(event.target.value)} error={errors.password} autoComplete={isSignup ? "new-password" : "current-password"}/>{isSignup && <PasswordField id="confirm-password" label="Confirm password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} error={errors.confirmPassword} autoComplete="new-password"/>}{notice && <div className="connection-notice" role="alert">{notice}</div>}<button className="submit-button" type="submit" disabled={busy}>{busy ? "Please wait…" : isSignup ? "Create account" : "Continue"}<span aria-hidden="true">→</span></button></form><p className="mode-switch">{isSignup ? "Already have an account?" : "New to PaperPilot?"}{" "}<button type="button" onClick={() => switchMode(isSignup ? "signin" : "signup")}>{isSignup ? "Sign in" : "Create an account"}</button></p></section><footer className="site-footer"><span>PaperPilot</span><span>Research with sources in view.</span></footer></main>;
}

const STAGE_LABELS = {search:"Search",relevance:"Relevance",select:"Select sources",extract:"Extract",gate:"Evidence check",claims:"Claims",validate:"Validation",outline:"Outline",write:"Writing",check:"Quality checks",cite:"Citations",assemble:"Assembly",report:"Report"};
const TERMINAL = new Set(["completed", "draft_needs_review", "failed", "stopped"]);
const STATUS_LABELS = {queued:"Queued",running:"In progress",waiting_for_user:"Waiting for you",completed:"Paper ready",draft_needs_review:"Draft ready for review",failed:"Could not create paper",stopped:"Stopped"};

function PaperDraftCard({ paper, quality, onOpen, onDownload, canDownload, openButtonRef }) {
  const summary = paper.abstract || "Your research draft is ready to review.";
  return <section className="draft-card" aria-label="Research paper draft">
    <div className="draft-card-mark"><BrandMark/></div>
    <div className="draft-card-copy">
      <div className="draft-card-overline">Research draft <span className={`quality-pill quality-${quality}`}>{quality === "passed" ? "Checks passed" : "Needs review"}</span></div>
      <h2>{paper.title}</h2>
      <p>{summary}</p>
      <div className="draft-card-actions"><button ref={openButtonRef} className="primary-small" type="button" onClick={onOpen}>Open paper <span aria-hidden="true">↗</span></button>{canDownload && <button className="text-button" type="button" onClick={onDownload}>Download DOCX</button>}</div>
    </div>
  </section>;
}

function PaperContents({ result }) {
  const paper = result.paper;
  return <article className="paper-document">
    <div className="paper-heading"><div><span className={`quality-pill quality-${result.quality_status}`}>{result.quality_status === "passed" ? "Automated checks passed" : "Draft — needs review"}</span><h1>{paper.title}</h1></div></div>
    {paper.limited_evidence && <p className="limited-warning">This draft is based on limited evidence. Review the sources and claims carefully.</p>}
    <h2>Abstract</h2><p>{paper.abstract}</p>
    {paper.keywords?.length > 0 && <p className="keyword-line"><strong>Keywords:</strong> {paper.keywords.join(", ")}</p>}
    {paper.sections?.map((section) => <section className="paper-section" key={section.section_id || section.heading}><h2>{section.heading}</h2>{section.sentences?.map((sentence, i) => <p key={sentence.sentence_id || i}>{sentence.text}{sentence.citation_numbers?.length ? <sup> [{sentence.citation_numbers.join(", ")}]</sup> : null}</p>)}</section>)}
    <h2>References</h2><ol className="reference-list">{paper.references?.map((ref) => <li key={ref.number}>{ref.ieee}</li>)}</ol>
  </article>;
}

function Workspace({ user, onSignOut }) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [isMobileViewport, setIsMobileViewport] = useState(() => window.matchMedia("(max-width: 760px)").matches);
  const mobileNavToggle = useRef(null);
  const mobileNavPanel = useRef(null);
  const wasMobileNavOpen = useRef(false);
  const [history, setHistory] = useState([]);
  const [deletingConversationId, setDeletingConversationId] = useState(null);
  const [job, setJob] = useState(null);
  const [paper, setPaper] = useState(null);
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [activeAction, setActiveAction] = useState(false);
  const [messageText, setMessageText] = useState("");
  const [messageAction, setMessageAction] = useState("auto");
  const [paperOpen, setPaperOpen] = useState(false);
  const [paperPanelIsOverlay, setPaperPanelIsOverlay] = useState(false);
  const paperOpenButton = useRef(null);
  const paperCloseButton = useRef(null);
  const paperPanelRoot = useRef(null);
  const followupTextarea = useRef(null);
  const messageEnd = useRef(null);
  const [topic, setTopic] = useState("");
  const [topicError, setTopicError] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const query = window.matchMedia("(max-width: 760px)");
    const updateViewport = () => {
      setIsMobileViewport(query.matches);
      if (!query.matches) setMobileNavOpen(false);
    };
    updateViewport();
    query.addEventListener("change", updateViewport);
    return () => query.removeEventListener("change", updateViewport);
  }, []);

  useEffect(() => {
    if (!mobileNavOpen) {
      if (wasMobileNavOpen.current && isMobileViewport) mobileNavToggle.current?.focus();
      wasMobileNavOpen.current = false;
      return undefined;
    }
    wasMobileNavOpen.current = true;
    mobileNavPanel.current?.querySelector(".mobile-nav-close")?.focus();
    function onKeyDown(event) {
      if (event.key === "Escape") setMobileNavOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen, isMobileViewport]);

  function trapMobileNavFocus(event) {
    if (!mobileNavOpen || event.key !== "Tab") return;
    const items = [...(mobileNavPanel.current?.querySelectorAll('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])') || [])];
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }

  async function loadHistory() {
    setLoadingHistory(true);
    try { const data = await apiRequest("/conversations"); setHistory(data.items || []); setError(""); }
    catch (e) { setError(e.message); }
    finally { setLoadingHistory(false); }
  }

  async function deleteConversation(item) {
    const confirmed = window.confirm(`Delete “${item.topic}”? This permanently removes the chat, paper drafts, messages, revisions, and downloadable files.`);
    if (!confirmed) return;
    setDeletingConversationId(item.id);
    try {
      await apiRequest(`/conversations/${item.id}`, { method: "DELETE" });
      setHistory((items) => items.filter((entry) => entry.id !== item.id));
      if (job?.conversation_id === item.id) createNew();
    } catch (deleteError) {
      window.alert(deleteError.message || "This chat could not be deleted. Try again.");
    } finally {
      setDeletingConversationId(null);
    }
  }

  useEffect(() => { loadHistory(); }, []);

  useEffect(() => {
    const textarea = followupTextarea.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 120)}px`;
    textarea.style.overflowY = textarea.scrollHeight > 120 ? "auto" : "hidden";
  }, [messageText, paper]);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 920px)");
    const update = () => setPaperPanelIsOverlay(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (!paperOpen) return undefined;
    paperCloseButton.current?.focus();
    function onKeyDown(event) {
      if (event.key === "Escape") closePaper();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [paperOpen]);

  useEffect(() => {
    if (!messages.length && !activeAction) return;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    messageEnd.current?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "end" });
  }, [messages.length, activeAction]);

  function closePaper() {
    setPaperOpen(false);
    window.requestAnimationFrame(() => paperOpenButton.current?.focus());
  }

  function trapPaperFocus(event) {
    if (!paperPanelIsOverlay || event.key !== "Tab") return;
    const elements = [...(paperPanelRoot.current?.querySelectorAll('button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])') || [])];
    if (!elements.length) return;
    const first = elements[0];
    const last = elements[elements.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }

  async function openConversation(id) {
    setError(""); setPaper(null); setPaperOpen(false); setMessageText(""); setMessageAction("auto");
    try {
      const data = await apiRequest(`/conversations/${id}`);
      setJob(data.job);
      setConversationId(data.conversation.id);
      setMessages(data.messages || []);
      setActiveAction(Boolean(data.conversation.active_action));
      const result = await loadSavedPaper(data.job, apiRequest);
      if (result) setPaper(result);
    } catch (e) { setError(e.message); }
    finally { setMobileNavOpen(false); }
  }

  useEffect(() => {
    if (!job?.id || TERMINAL.has(job.status)) return undefined;
    let cancelled = false;
    const poll = async () => {
      try {
        const latest = await apiRequest(`/research-jobs/${job.id}`);
        if (cancelled) return;
        setJob(latest);
        if (latest.paper_available && !paper) {
          const result = await loadSavedPaper(latest, apiRequest);
          if (!cancelled && result) setPaper(result);
        }
        if (TERMINAL.has(latest.status)) loadHistory();
      } catch (e) { if (!cancelled) setError(e.message); }
    };
    poll();
    const timer = setInterval(poll, 3000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [job?.id, job?.status, paper]);

  useEffect(() => {
    if (!conversationId || !paper) return undefined;
    let cancelled = false;
    let seenRevision = null;
    let seenUpdated = null;
    const refresh = async () => {
      try {
        const data = await apiRequest(`/conversations/${conversationId}`);
        if (cancelled) return;
        setMessages(data.messages || []);
        setActiveAction(Boolean(data.conversation.active_action));
        if (data.job) {
          setJob(data.job);
          if (seenRevision !== data.revision_number || seenUpdated !== data.job.updated_at) {
            seenRevision = data.revision_number;
            seenUpdated = data.job.updated_at;
            const updated = await loadSavedPaper(data.job, apiRequest);
            if (!cancelled && updated) setPaper(updated);
          }
        }
      } catch (e) { if (!cancelled) setError(e.message); }
    };
    refresh();
    const timer = setInterval(refresh, 2500);
    return () => { cancelled = true; clearInterval(timer); };
  }, [conversationId, Boolean(paper)]);

  async function startResearch(event) {
    event.preventDefault();
    const clean = topic.trim().replace(/\s+/g, " ");
    if (clean.length > 300) { setTopicError("Keep the topic to 300 characters or fewer."); return; }
    if (clean.length < 10 || clean.split(" ").length < 3) { setTopicError("Enter at least three words and ten characters."); return; }
    setBusy(true); setTopicError(""); setError(""); setPaper(null);
    try {
      const newJob = await apiRequest("/research-jobs", { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ topic: clean }) });
      setJob(newJob); setConversationId(newJob.conversation_id); setMessages([]); setActiveAction(false); setPaper(null); setPaperOpen(false); setMessageText(""); setMessageAction("auto"); setTopic(""); await loadHistory();
    } catch (e) { setTopicError(e.message); }
    finally { setBusy(false); }
  }

  async function evidenceDecision(decision) {
    try { const updated = await apiRequest(`/research-jobs/${job.id}/evidence-decision`, { method: "POST", body: JSON.stringify({ decision }) }); setJob(updated); }
    catch (e) { setError(e.message); }
  }

  async function sendMessage(event) {
    event.preventDefault();
    const content = messageText.trim();
    if (!content || !conversationId || activeAction) return;
    setBusy(true); setError("");
    try {
      await apiRequest(`/conversations/${conversationId}/messages`, { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ content, action: messageAction, client_message_id: crypto.randomUUID() }) });
      setMessageText(""); setMessageAction("auto");
      const data = await apiRequest(`/conversations/${conversationId}`);
      setMessages(data.messages || []); setActiveAction(Boolean(data.conversation.active_action));
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function downloadDocx() {
    try {
      const response = await fetch(`/api/research-jobs/${job.id}/docx`, { credentials: "include" });
      if (!response.ok) throw new Error("The document could not be downloaded.");
      const blob = await response.blob(); const url = URL.createObjectURL(blob); const link = document.createElement("a");
      link.href = url; link.download = "paperpilot-research-paper.docx"; link.click(); URL.revokeObjectURL(url);
    } catch (e) { setError(e.message); }
  }

  function createNew() { setMobileNavOpen(false); setJob(null); setPaper(null); setConversationId(null); setMessages([]); setActiveAction(false); setPaperOpen(false); setMessageText(""); setMessageAction("auto"); setTopic(""); setTopicError(""); setError(""); }

  return <main className="workspace">
    {mobileNavOpen && <button className="mobile-nav-backdrop" type="button" tabIndex={-1} aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
    <aside ref={mobileNavPanel} className={`workspace-sidebar${mobileNavOpen ? " mobile-nav-open" : ""}`} id="research-navigation" aria-label="Research navigation" role={mobileNavOpen ? "dialog" : undefined} aria-modal={mobileNavOpen || undefined} aria-hidden={isMobileViewport && !mobileNavOpen} inert={isMobileViewport && !mobileNavOpen ? true : undefined} onKeyDown={trapMobileNavFocus}>
      <div className="sidebar-heading"><div className="workspace-brand"><BrandLockup/></div><button className="mobile-nav-close" type="button" onClick={() => setMobileNavOpen(false)} aria-label="Close navigation">×</button></div>
      <button className="new-research-button" onClick={createNew}><span aria-hidden="true">＋</span><span>New research</span></button>
      <div className="history-heading">Recent research</div>
      <div className="history-list">{loadingHistory ? <p className="sidebar-muted">Loading research…</p> : history.length ? history.map((item) => {
        const processing = ["queued", "running", "waiting_for_user"].includes(item.status);
        return <div key={item.id} className={`history-row${job?.conversation_id === item.id ? " active" : ""}`}>
          <button className="history-item" onClick={() => openConversation(item.id)}><span className="history-topic">{item.topic}</span><span className={`history-status status-${item.status}`}>{STATUS_LABELS[item.status] || item.status}</span></button>
          <button className="history-delete-button" type="button" onClick={() => deleteConversation(item)} disabled={processing || deletingConversationId === item.id} aria-label={`Delete chat: ${item.topic}`} title={processing ? "Wait for this research to finish before deleting it" : "Delete chat"}>
            {deletingConversationId === item.id ? "…" : <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3m3 0-.8 13H6.8L6 7m4 4v5m4-5v5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"/></svg>}
          </button>
        </div>;
      }) : <p className="sidebar-muted">Your research history will appear here.</p>}</div>
      <div className="account-menu"><span className="user-avatar">{user.email.slice(0,1).toUpperCase()}</span><span className="account-email">{user.email}</span><button onClick={() => { setMobileNavOpen(false); onSignOut(); }} aria-label="Sign out" title="Sign out">↗</button></div>
    </aside>
    <section className="workspace-main" inert={mobileNavOpen ? true : undefined}>
      <header className="workspace-topbar"><button ref={mobileNavToggle} className="mobile-nav-toggle" type="button" aria-label="Open navigation" aria-controls="research-navigation" aria-expanded={mobileNavOpen} onClick={() => setMobileNavOpen(true)}><span/><span/><span/></button><div className="topbar-title">{job ? job.topic : "Research workspace"}</div><span className="workspace-user">{user.email}</span></header>
      <div className="workspace-body">
        <div className={`conversation-pane${job ? " has-conversation" : " is-empty-state"}`}>
          {!job ? <div className="conversation-scroll empty-scroll"><div className="empty-workspace"><div className="empty-icon"><BrandMark/></div><h1>What are you researching?</h1><p>Start with a topic. PaperPilot will find sources and build your draft with you.</p><form className="topic-composer" onSubmit={startResearch}><textarea value={topic} onChange={(e) => { setTopic(e.target.value); setTopicError(""); }} placeholder="For example: How does urban tree cover affect summer heat in large cities?" rows={3} maxLength={301} aria-label="Research topic"/><div className="composer-bottom"><span>{topic.length}/300 · at least 3 words</span><button className="start-research-button" type="submit" disabled={busy}>{busy ? "Starting…" : "Start research"}<span className="start-research-arrow" aria-hidden="true"><svg viewBox="0 0 20 20" fill="none"><path d="M3.5 10h12m-5-5 5 5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"/></svg></span></button></div></form>{topicError && <p className="field-error composer-error" role="alert">{topicError}</p>}</div></div> : <>
            <div className="conversation-scroll">
              <div className="conversation-content">
                {error && <div className="workspace-error" role="alert">{error}<button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
                <div className="topic-message"><div className="message-avatar user-avatar">{user.email.slice(0,1).toUpperCase()}</div><div><div className="message-label">Your research topic</div><p>{job.topic}</p></div></div>
                <div className="assistant-message"><div className="message-avatar assistant-avatar"><BrandMark/></div><div className="assistant-content"><div className="message-label">PaperPilot <span className={`job-status status-${job.status}`}>{STATUS_LABELS[job.status] || job.status}</span></div>
                  {job.status === "queued" || job.status === "running" ? <><p className="progress-intro">{job.status === "queued" ? "Your research is in the queue." : `Working on ${STAGE_LABELS[job.current_stage] || "your research"}.`}</p><div className="stage-list">{Object.entries(job.stages || {}).map(([name, state]) => <div className={`stage-row stage-${state}`} key={name}><span className="stage-dot">{state === "done" ? "✓" : state === "running" ? "·" : ""}</span><span>{STAGE_LABELS[name] || name}</span><span className="stage-state">{state === "done" ? "Done" : state === "running" ? "In progress" : state === "pending" ? "Waiting" : state === "waiting_for_user" ? "Needs your choice" : state}</span></div>)}</div></> : null}
                  {job.status === "waiting_for_user" && <div className="evidence-card"><p>{job.evidence_gate?.message || "The evidence check needs your decision before the run can continue."}</p><div><button className="secondary-button" onClick={() => evidenceDecision("stop")}>Stop this run</button><button className="primary-small" onClick={() => evidenceDecision("continue")}>Continue with limited evidence</button></div></div>}
                  {job.error && <div className="job-error">{job.error}</div>}
                  {paper && <PaperDraftCard paper={paper.paper} quality={paper.quality_status} onOpen={() => setPaperOpen(true)} onDownload={downloadDocx} canDownload={job.docx_available} openButtonRef={paperOpenButton} />}
                </div></div>
                <div className="conversation-messages">{messages.map((message) => <div className={`chat-message chat-${message.role}`} key={message.id}><div className={`message-avatar ${message.role === "user" ? "user-avatar" : "assistant-avatar"}`}>{message.role === "user" ? user.email.slice(0,1).toUpperCase() : <BrandMark/>}</div><div><div className="message-label">{message.role === "user" ? "You" : "PaperPilot"}</div>{message.role === "assistant" ? <MessageContent content={message.content}/> : <p>{message.content}</p>}</div></div>)}{activeAction && <div className="chat-message chat-assistant" role="status"><div className="message-avatar assistant-avatar"><BrandMark/></div><div><div className="message-label">PaperPilot</div><p className="action-working">Working on your request…</p></div></div>}<div ref={messageEnd}/></div>
                {job.warnings?.length > 0 && <details className="warning-list"><summary>Research details</summary><ul>{job.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></details>}
              </div>
            </div>
            {paper && <form className="followup-composer" onSubmit={sendMessage} aria-label="Continue the research conversation"><FollowupActionMenu value={messageAction} onChange={setMessageAction} disabled={activeAction}/><textarea ref={followupTextarea} value={messageText} onChange={(event)=>setMessageText(event.target.value)} placeholder={messageAction==="question"?"Ask about the paper or its sources…":"Ask a question or tell PaperPilot what to change…"} rows={1} maxLength={4000} aria-label="Follow-up message" disabled={activeAction}/><div className="composer-bottom"><span>{messageText.length}/4000</span><button type="submit" disabled={busy||activeAction||!messageText.trim()}>{busy?"Sending…":"Send"}<span aria-hidden="true">→</span></button></div></form>}
          </>}
        </div>
        {paper && paperOpen && <aside ref={paperPanelRoot} className={`paper-panel${paperPanelIsOverlay ? " paper-panel-overlay" : ""}`} role={paperPanelIsOverlay ? "dialog" : "complementary"} aria-label="Research paper" aria-modal={paperPanelIsOverlay || undefined} onKeyDown={trapPaperFocus}>
          <header className="paper-panel-header"><div className="paper-panel-heading"><span className="eyebrow">Current draft</span><strong>{paper.paper.title}</strong></div><div className="paper-panel-actions">{job.docx_available && <button className="paper-icon-action" type="button" onClick={downloadDocx} aria-label="Download paper as DOCX" title="Download DOCX"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3v11m0 0 4-4m-4 4-4-4M4 17v3h16v-3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"/></svg></button>}<button ref={paperCloseButton} className="paper-icon-action close-paper" type="button" onClick={closePaper} aria-label="Close paper" title="Close paper">×</button></div></header>
          <div className="paper-panel-scroll"><PaperContents result={paper}/></div>
        </aside>}
      </div>
    </section>
  </main>;
}

export default function App() {
  const [user, setUser] = useState(null);
  const [checkingSession, setCheckingSession] = useState(true);
  useEffect(() => {
    apiRequest("/auth/me").then((data) => setUser(data.user)).catch(() => setUser(null)).finally(() => setCheckingSession(false));
  }, []);
  async function signOut() { try { await apiRequest("/auth/logout", { method: "POST" }); } finally { setUser(null); } }
  if (checkingSession) return <main className="loading-screen"><BrandMark/>Loading PaperPilot…</main>;
  return user ? <Workspace user={user} onSignOut={signOut}/> : <AuthScreen onAuthenticated={setUser}/>;
}
