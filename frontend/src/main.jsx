import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { errorMessage, NETWORK_ERROR_MESSAGE } from "./errorMessage.mjs";
import logoImage from "./assets/careercompass-logo-transparent.png";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.PROD ? "" : "http://127.0.0.1:8000");
// A thread id is a secret, so it must be unguessable.
// getRandomValues works on any page; randomUUID needs a secure page.
function makeThreadId() {
  const bytes = new Uint8Array(16);
  globalThis.crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
const threadId = makeThreadId();

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: { "X-Thread-ID": threadId, ...(options.headers || {}) },
    });
  } catch {
    throw new Error(NETWORK_ERROR_MESSAGE);
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorMessage(payload, response.status));
  return payload;
}

function Icon({ children }) {
  return <span className="icon" aria-hidden="true">{children}</span>;
}

function App() {
  const [file, setFile] = useState(null);
  const [profileResult, setProfileResult] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [matches, setMatches] = useState(null);
  const [jobs, setJobs] = useState(null);
  const [chatMessage, setChatMessage] = useState("");
  const [chat, setChat] = useState([]);
  const [query, setQuery] = useState("Remote Python internships");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const chatInputRef = useRef(null);
  const searchInputRef = useRef(null);
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem("careercompass-theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch { /* Use the operating-system preference when storage is unavailable. */ }
    return globalThis.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#07111f" : "#f5f2e9");
    try { localStorage.setItem("careercompass-theme", theme); } catch { /* Theme still works for this page. */ }
  }, [theme]);

  const profile = profileResult?.profile;
  const recommendations = useMemo(
    () => (matches?.skill_gaps || []).map((gap) => ({
      ...gap,
      reason: `${gap.skill} appears in ${gap.jobs_requiring} of ${gap.jobs_considered} relevant jobs.`,
      direction: `Build a small practical project using ${gap.skill}, then add it to your portfolio.`,
    })),
    [matches],
  );

  function selectCv(candidate) {
    if (candidate && !candidate.name.toLowerCase().endsWith(".pdf")) {
      setFile(null);
      setError("Choose a PDF CV before analysis.");
      return;
    }
    setFile(candidate);
    setError("");
  }

  async function analyze() {
    if (!file) return;
    setBusy("analyze"); setError(""); setMatches(null); setConfirmed(false);
    const body = new FormData(); body.append("file", file);
    try {
      setProfileResult(await request("/api/profile/analyze", { method: "POST", body }));
    } catch (cause) { setError(cause.message); } finally { setBusy(""); }
  }

  async function confirm() {
    setBusy("confirm"); setError("");
    try {
      await request("/api/profile/confirm", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile }),
      });
      setConfirmed(true);
    } catch (cause) { setError(cause.message); } finally { setBusy(""); }
  }

  async function match() {
    setBusy("match"); setError("");
    try { setMatches(await request("/api/jobs/match", { method: "POST" })); }
    catch (cause) { setError(cause.message); } finally { setBusy(""); }
  }

  async function search() {
    if (!query.trim()) return;
    setBusy("search"); setError("");
    try {
      setJobs(await request("/api/jobs/search", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      }));
    } catch (cause) { setError(cause.message); } finally { setBusy(""); }
  }

  async function sendChat() {
    if (!chatMessage.trim()) return;
    const message = chatMessage.trim();
    setChatMessage(""); setBusy("chat"); setError("");
    setChat((items) => [...items, { role: "user", content: message }]);
    try {
      const result = await request("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
      });
      setChat((items) => [...items, { role: "assistant", content: result.response, intent: result.intent }]);
      if (result.intent) setJobs((current) => current ? { ...current, intent: result.intent } : current);
      if (result.jobs) setJobs({
        query: message,
        intent: result.intent,
        total: result.total,
        jobs: result.jobs,
        personalized: result.personalized,
        unavailable_sources: result.unavailable_sources,
      });
      if (result.matches) setMatches(result);
    } catch (cause) { setError(cause.message); } finally { setBusy(""); }
  }

  return (
    <div className="app-shell">
      <CompassCursor />
      <svg className="logo-filter-definitions" aria-hidden="true" focusable="false">
        <filter id="careercompass-dark-logo" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feFlood floodColor="#ffffff" result="white" />
          <feComposite in="white" in2="SourceAlpha" operator="in" result="whiteArtwork" />
          <feColorMatrix
            in="SourceGraphic"
            type="matrix"
            values="0 0 0 0 0
                    0 0 0 0 0
                    0 0 0 0 0
                    3 0 -3 0 0"
            result="amberMask"
          />
          <feComposite in="amberMask" in2="SourceAlpha" operator="in" result="boundedAmberMask" />
          <feComposite in="SourceGraphic" in2="boundedAmberMask" operator="in" result="amberArtwork" />
          <feMerge><feMergeNode in="whiteArtwork" /><feMergeNode in="amberArtwork" /></feMerge>
        </filter>
      </svg>
      <header className="topbar">
        <a className="brand" href="/" aria-label="CareerCompass home"><CompassMark /><span>CareerCompass</span></a>
        <div className="topbar-actions">
          <div className="thread-status"><span className="status-dot" /> Private workspace · thread synced</div>
          <button className="theme-toggle" type="button" onClick={() => setTheme((value) => value === "dark" ? "light" : "dark")} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`} aria-pressed={theme === "dark"}>
            <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span><span>{theme === "dark" ? "Light" : "Dark"}</span>
          </button>
        </div>
      </header>
      <main>
        <section className="hero">
          <div className="hero-copy">
            <p className="eyebrow"><span>Live career navigation</span></p>
            <h1>Point your career toward work that <em>fits.</em></h1>
            <p className="hero-text">Turn your CV into a trusted profile, search live opportunities with hard constraints, and see the skills that move you closer.</p>
            <div className="hero-actions"><a className="hero-primary" href="#profile">Set my direction <span>↘</span></a><a className="hero-secondary" href="#jobs">Explore opportunities</a></div>
          </div>
          <div className="hero-instrument" aria-label="CareerCompass navigation system">
            <div className="logo-crop"><img src={logoImage} alt="CareerCompass, AI-Powered Career Assistant" /></div>
            <div className="bearing-map" aria-hidden="true"><span className="orbit one" /><span className="orbit two" /><span className="needle" /><span className="bearing-label north">N</span><span className="bearing-label east">E</span><span className="bearing-label south">S</span><span className="bearing-label west">W</span></div>
            <div className="instrument-footer"><span><b>02</b> live sources</span><span>CV-grounded matching</span></div>
          </div>
        </section>

        <section className="workspace-grid">
          <aside className="sidebar">
            <div className="side-label">Your workspace</div>
            <nav>
              <a className="nav-item active" href="#profile"><Icon>✦</Icon> Profile <span>01</span></a>
              <a className="nav-item" href="#jobs"><Icon>↗</Icon> Opportunities <span>02</span></a>
              <a className="nav-item" href="#gaps"><Icon>◒</Icon> Skill gaps <span>03</span></a>
            </nav>
            <div className="privacy-note"><strong>Private by design</strong><p>Your profile stays isolated to this browser thread.</p></div>
          </aside>

          <div className="content">
            {error && <div className="alert" role="alert"><strong>Something needs attention.</strong> {error}</div>}
            <section className="section" id="profile">
              <div className="section-heading"><div><p className="section-kicker">01 / Profile</p><h2>Start with your CV</h2></div><span className="section-rule" /></div>
              <div className={`upload-zone ${file ? "has-file" : ""} ${dragActive ? "is-dragging" : ""}`} onDragOver={(event) => { event.preventDefault(); setDragActive(true); }} onDragLeave={() => setDragActive(false)} onDrop={(event) => { event.preventDefault(); setDragActive(false); selectCv(event.dataTransfer.files?.[0] || null); }}>
                <input id="cv-file" type="file" accept="application/pdf,.pdf" onChange={(event) => selectCv(event.target.files?.[0] || null)} />
                <label htmlFor="cv-file"><span className="upload-icon">↑</span><strong>{file ? file.name : "Drop your PDF here"}</strong><span>{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB · Ready to analyze` : "or browse from your computer · PDF only"}</span></label>
              </div>
              <button className="primary-button" disabled={!file || busy === "analyze"} onClick={analyze}>{busy === "analyze" ? "Analyzing your CV…" : "Analyze CV"} <span>→</span></button>
              {profile && <div className="profile-card">
                <div className="profile-summary"><div className="avatar">CC</div><div><p className="muted">Extracted professional profile</p><h3>{profile.target_role === "none" ? "Career direction not specified" : profile.target_role}</h3><p>{profile.summary || "No summary provided."}</p></div><span className={`review-pill ${profileResult.needs_review ? "review" : ""}`}>{profileResult.needs_review ? "Review suggested" : "Ready to review"}</span></div>
                <div className="profile-details"><div><span className="detail-label">Experience</span><strong>{profile.experience_level}</strong></div><div><span className="detail-label">Skills</span><div className="tags">{profile.skills.map((skill) => <span className="tag" key={skill}>{skill}</span>)}</div></div></div>
                {!!profileResult.warnings?.length && <div className="warnings"><strong>Review notes</strong>{profileResult.warnings.map((warning) => <p key={warning}>{warning}</p>)}</div>}
                {!confirmed ? <button className="secondary-button" disabled={busy === "confirm"} onClick={confirm}>{busy === "confirm" ? "Confirming…" : "Confirm profile & unlock matching"}</button> : <div className="confirmed">✓ Profile confirmed for this thread</div>}
              </div>}
            </section>

            <section className="section" id="jobs">
              <div className="section-heading"><div><p className="section-kicker">02 / Opportunities</p><h2>Find work that fits</h2></div><span className="section-rule" /></div>
              <div className="chat-panel"><div className="chat-header"><div><p className="section-kicker">CareerCompass agent</p><strong>Ask naturally. Keep the same thread.</strong></div><span className="agent-live"><span className="status-dot" />Live</span></div><div className="chat-messages">{chat.length ? chat.map((item, index) => <div className={`chat-message ${item.role}`} key={`${item.role}-${index}`}><span>{item.role === "user" ? "You" : "AI"}</span><p>{item.content}</p>{item.intent && <Intent intent={item.intent} />}</div>) : <p className="muted">Try “Find me remote Python internships” or “Only show opportunities in Algeria”.</p>}</div><div className="chat-input"><div className="field-shell"><input ref={chatInputRef} aria-label="Message CareerCompass" value={chatMessage} onChange={(event) => setChatMessage(event.target.value)} onKeyDown={(event) => event.key === "Enter" && sendChat()} placeholder="Ask about your next move…" />{chatMessage && <button type="button" className="clear-button" aria-label="Clear message" onClick={() => { setChatMessage(""); chatInputRef.current?.focus(); }}>×</button>}</div><button className="dark-button" disabled={busy === "chat"} onClick={sendChat}>{busy === "chat" ? "Thinking…" : "Send"} ↗</button></div></div>
              <div className="search-row"><div className="field-shell"><input ref={searchInputRef} aria-label="Search jobs" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Role, skill, location, or work mode" />{query && <button type="button" className="clear-button" aria-label="Clear job search" onClick={() => { setQuery(""); searchInputRef.current?.focus(); }}>×</button>}</div><button className="dark-button" disabled={busy === "search"} onClick={search}>{busy === "search" ? "Searching…" : "Search jobs"} <span>↗</span></button></div>
              {jobs?.intent && <Intent intent={jobs.intent} />}
              {jobs && <div className="result-meta"><strong>{jobs.total}</strong> live roles found for “{jobs.query}”{jobs.personalized && <span> · ranked using your confirmed CV</span>}</div>}
              {jobs?.jobs?.length > 0 && <div className="job-list">{jobs.jobs.map((job) => <JobCard job={job} key={job.url || job.title} />)}</div>}
              {jobs && !jobs.jobs.length && <Empty text={emptySearchText(jobs.intent)} />}
              {confirmed && <><div className="matches-header"><div><p className="section-kicker">Personalized</p><h3>Your matches</h3></div><button className="link-button" disabled={busy === "match"} onClick={match}>{busy === "match" ? "Matching…" : "Match my profile →"}</button></div>{matches?.matches?.length > 0 && <div className="job-list">{matches.matches.map((job) => <MatchCard match={job} key={job.url || job.job_title} />)}</div>}{matches && !matches.matches.length && <Empty text="No strong matches in the current job pool." />}</>}
            </section>

            {matches && <section className="section" id="gaps">
              <div className="section-heading"><div><p className="section-kicker">03 / Direction</p><h2>Close the gap</h2></div><span className="section-rule" /></div>
              <div className="gap-layout"><div><h3>Skills you have</h3><div className="tags large">{profile.skills.map((skill) => <span className="tag" key={skill}>{skill}</span>)}</div></div><div><h3>Priority skills to learn</h3>{matches.skill_gaps.length ? <div className="gap-list">{matches.skill_gaps.map((gap) => <div className="gap-row" key={gap.skill}><span className={`priority ${gap.priority}`}>{gap.priority}</span><strong>{gap.skill}</strong><span>{gap.jobs_requiring}/{gap.jobs_considered} relevant roles</span></div>)}</div> : <Empty text="No recurring skill gaps were found." />}</div></div>
              <div className="learning"><div><p className="section-kicker">A practical next step</p><h3>Recommended learning</h3></div>{recommendations.length ? <div className="recommendation-list">{recommendations.map((item) => <div className="recommendation" key={item.skill}><span className="rec-arrow">↗</span><div><strong>{item.skill}</strong><p>{item.reason} {item.direction}</p></div></div>)}</div> : <p className="muted">Confirm a profile and match it to live roles to generate recommendations.</p>}</div>
            </section>}
          </div>
        </section>
      </main>
      <footer><span><CompassMark /> CareerCompass AI</span><span>Real profile extraction · Real job data · No invented results</span></footer>
    </div>
  );
}

function JobCard({ job }) {
  return <article className="job-card"><div><h3>{job.title}</h3><p className="company">{job.company} · {job.location}</p><div className="job-meta"><span>{job.job_type}</span>{job.salary && job.salary !== "Not listed" && <span>{job.salary}</span>}</div></div><a className="apply-button" href={safeHref(job.url)} target="_blank" rel="noreferrer">View role ↗</a><div className="tags">{(Array.isArray(job.tags) ? job.tags : Array.isArray(job.skills) ? job.skills : []).map((tag, index) => <span className="tag subtle" key={`${tag}-${index}`}>{tag}</span>)}</div></article>;
}
function MatchCard({ match }) {
  return <article className="job-card match-card"><div className="score">{match.match_score}<small>/100</small></div><div className="match-main"><h3>{match.job_title}</h3><p className="company">{match.company} · {match.location}</p><p className="explanation">{match.explanation}</p><div className="match-columns"><div><span className="detail-label">Matching skills</span><p>{match.matching_skills.join(" · ") || "None found"}</p></div><div><span className="detail-label">Missing skills</span><p>{match.missing_skills.join(" · ") || "None identified"}</p></div></div></div><a className="apply-button" href={safeHref(match.url)} target="_blank" rel="noreferrer">View role ↗</a></article>;
}
function Empty({ text }) { return <div className="empty">{text}</div>; }
function CompassMark() {
  return <span className="compass-mark" aria-hidden="true"><span /></span>;
}

function CompassCursor() {
  const cursorRef = useRef(null);
  useEffect(() => {
    const finePointer = globalThis.matchMedia?.("(pointer: fine)").matches;
    const reduceMotion = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (!finePointer || reduceMotion) return undefined;
    let previousX = 0;
    let previousY = 0;
    const move = (event) => {
      const angle = Math.atan2(event.clientY - previousY, event.clientX - previousX) * (180 / Math.PI) + 45;
      previousX = event.clientX;
      previousY = event.clientY;
      if (cursorRef.current) {
        cursorRef.current.style.setProperty("--cursor-x", `${event.clientX}px`);
        cursorRef.current.style.setProperty("--cursor-y", `${event.clientY}px`);
        cursorRef.current.style.setProperty("--cursor-angle", `${angle}deg`);
        cursorRef.current.dataset.visible = "true";
      }
    };
    const hide = () => { if (cursorRef.current) cursorRef.current.dataset.visible = "false"; };
    globalThis.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("mouseleave", hide);
    return () => {
      globalThis.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("mouseleave", hide);
    };
  }, []);
  return <div className="compass-cursor" ref={cursorRef} aria-hidden="true"><span /></div>;
}
function Intent({ intent }) {
  const location = intent.remote_or_location ? `${intent.location} or remote` : (intent.location || "Any");
  return <div className="intent"><strong>Search intent</strong><span>Role: {intent.role || "Any"}</span><span>Type: {intent.opportunity_type}</span><span>Work mode: {intent.work_mode}</span><span>Location: {location}</span>{intent.skills?.map((skill) => <span key={skill}>{skill}</span>)}</div>;
}

function emptySearchText(intent) {
  if (intent?.location && !intent.remote_or_location) {
    return `No current roles matched ${intent.location}. Try “${intent.role || "jobs"} in ${intent.location} or remote”.`;
  }
  return "No current roles matched all of these constraints. Change one constraint and search again.";
}

function safeHref(url) {
  try {
    const parsed = new URL(String(url));
    return parsed.protocol === "https:" ? parsed.href : "#";
  } catch {
    return "#";
  }
}

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    console.error("CareerCompass UI error:", error);
  }

  render() {
    if (this.state.failed) {
      return (
        <div role="alert" style={{ padding: "2rem", maxWidth: "36rem", margin: "4rem auto", fontFamily: "system-ui, sans-serif" }}>
          <h2>Something went wrong while displaying this page.</h2>
          <p>Reload the page to start again. A reload starts a new session, so you will need to confirm your profile again.</p>
          <button onClick={() => window.location.reload()}>Reload</button>
        </div>
      );
    }
    return this.props.children;
  }
}

createRoot(document.getElementById("root")).render(<ErrorBoundary><App /></ErrorBoundary>);
