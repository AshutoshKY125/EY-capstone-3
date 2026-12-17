// Assistant chat, approval queue and the agent panels used inside other pages.
import { useEffect, useRef, useState } from "react";
import { dateTime, getSession, post, useData, useNames, words } from "../api";
import { Button, Card, Facts, Page, Table, Tag, useAction } from "../ui";

const AiNote = () => <p className="hint">AI-generated. Check it before you act on it.</p>;
const Sources = ({ items }) => (items?.length > 0 ? <p className="hint">Sources: {items.join("; ")}</p> : null);

/** Runs an agent task and keeps its answer. */
function useAgent(task, refs = {}) {
  const act = useAction();
  const [result, setResult] = useState(null);
  const start = async (text = "", extra = {}) => {
    setResult(null);
    const answer = await act(() => post("/agent-tasks", { task, text, refs: { ...refs, ...extra } }));
    if (answer) setResult(answer);
    return answer;
  };
  return [result, start];
}

const STARTERS = ["I need a skin doctor tomorrow morning", "What are the visiting hours?", "Explain my last bill"];

export function Assistant() {
  const [turns, setTurns] = useState([]);
  const [session, setSession] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [turns, busy]);

  const send = async (message, choice) => {
    setBusy(true);
    setText("");
    setTurns((t) => [...t.map((x) => ({ ...x, options: [] })), { from: "user", text: message }]);
    try {
      const answer = await post("/chat", { ...(session && { session_id: session }), ...(choice === undefined ? { message } : { choice }) });
      setSession(answer.session_id);
      setTurns((t) => [...t, { from: "assistant", text: answer.reply, ...answer }]);
    } catch (error) {
      setTurns((t) => [...t, { from: "assistant", text: error.message, status: "error" }]);
    }
    setBusy(false);
  };

  return (
    <Page title="Assistant" hint="Book, move or cancel a visit, or ask about the hospital. It can't diagnose or advise on medicines.">
      <section className="card chat">
        <div className="turns" aria-live="polite">
          {!turns.length && (
            <div className="row">{STARTERS.map((s) => <Button key={s} onClick={() => send(s)}>{s}</Button>)}</div>)}
          {turns.map((turn, i) => (
            <div key={i} className={`turn ${turn.from} ${turn.status === "escalated" ? "urgent" : ""}`}>
              <p className="prose">{turn.text}</p>
              <Sources items={turn.sources} />
              {turn.options?.length > 0 && (
                <div className="row">{turn.options.map((o, n) => (
                  <Button key={o} kind="primary" disabled={busy} onClick={() => send(o, n)}>{o.startsWith("Cancel") ? o : `Confirm ${o}`}</Button>))}</div>)}
            </div>))}
          {busy && <p className="hint">Working on it…</p>}
          <div ref={end} />
        </div>
        <form className="row compose" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) send(text.trim()); }}>
          <input aria-label="Message" placeholder="Type a message" value={text} maxLength={1500} onChange={(e) => setText(e.target.value)} />
          <button className="button primary" disabled={busy || !text.trim()}>Send</button>
        </form>
      </section>
      <p className="hint">In an emergency, call the emergency number or go to the Emergency Department.</p>
    </Page>
  );
}

export function Approvals() {
  const [status, setStatus] = useState("pending");
  const list = useData(`/approvals?status=${status}&size=50`, 8000);
  const names = useNames(list.items);
  return (
    <Page title="Approvals" hint="Agents prepare this work. Nothing takes effect until you decide."
      actions={<select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
        {["pending", "approved", "rejected", "expired"].map((s) => <option key={s} value={s}>{words(s)}</option>)}</select>}>
      {list.error && <div className="notice bad">{list.error}</div>}
      {!list.loading && !list.items.length && <Card><p className="empty">Nothing is waiting for you.</p></Card>}
      {list.items.map((t) => <ApprovalCard key={t.id} task={t} name={names[t.patient_id]} done={list.reload} />)}
    </Page>
  );
}

function ApprovalCard({ task, name, done }) {
  const act = useAction();
  const [content, setContent] = useState(task.content);
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const editable = ["summary", "explanation"].includes(task.kind);
  const pending = task.status === "pending";
  const urgent = task.kind === "escalation";
  const decide = (decision, message) => act(() => post(`/approvals/${task.id}`, {
    decision, ...(decision === "approved" && editable && { content }), ...(reason && { reason }) }), message).then(done);
  return (
    <Card title={task.title} actions={urgent ? <Tag value="failed">Urgent</Tag> : <Tag>AI-generated draft</Tag>}>
      <Facts items={[["Patient", name ?? task.patient_id], ["Prepared", dateTime(task.created_at)], ["Decide before", dateTime(task.expires_at)]]} />
      {pending && editable
        ? <textarea aria-label="Text to approve" rows={9} value={content} onChange={(e) => setContent(e.target.value)} style={{ margin: "14px 0" }} />
        : <p className="prose" style={{ margin: "14px 0" }}>{task.content}</p>}
      {pending && !rejecting && <div className="row">
        <Button kind="primary" onClick={() => decide("approved", urgent ? "Marked as handled" : "Approved")}>
          {{ explanation: "Release to patient", claim: "Submit claim", escalation: "I am handling this" }[task.kind] ?? "Approve"}</Button>
        {!urgent && <Button kind="danger" onClick={() => setRejecting(true)}>Reject</Button>}</div>}
      {rejecting && <div className="row">
        <input aria-label="Reason" placeholder="Reason for rejecting" value={reason} onChange={(e) => setReason(e.target.value)} />
        <Button kind="danger" disabled={!reason.trim()} onClick={() => decide("rejected", "Rejected")}>Reject</Button>
        <Button onClick={() => setRejecting(false)}>Keep</Button></div>}
    </Card>
  );
}

export function TriagePanel({ encounter, reload }) {
  const act = useAction();
  const [text, setText] = useState("");
  const [result, ask] = useAgent("triage", { encounter_id: encounter.id, patient_id: encounter.patient_id });
  const [urgency, setUrgency] = useState("");
  const latest = encounter.triage?.at(-1);
  const suggestion = result?.data;
  const run = async () => { const r = await ask(text); if (r) setUrgency(r.data.urgency); };
  const save = () => act(() => post(`/encounters/${encounter.id}/triage`, {
    urgency, suggested_urgency: suggestion.urgency, department: suggestion.department, reasons: suggestion.reasons }), "Triage saved").then(reload);
  return (
    <Card title="Triage" actions={latest && <Tag value={latest.urgency === "immediate" ? "failed" : "waiting"}>{words(latest.urgency)}, {words(latest.department)}</Tag>}>
      <div className="field">
        <label htmlFor="symptoms">Reported symptoms</label>
        <textarea id="symptoms" rows={2} value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      <p className="row" style={{ margin: "12px 0" }}><Button disabled={text.trim().length < 5} onClick={run}>Suggest urgency</Button></p>
      {suggestion && <>
        <div className={`notice ${suggestion.urgency === "immediate" ? "bad" : ""}`}>
          <strong>{words(suggestion.urgency)}, {words(suggestion.department)}</strong>
          <ul>{suggestion.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          {suggestion.urgency === "immediate" && result.reply}
        </div>
        <Sources items={result.sources} /><AiNote />
        <div className="row" style={{ marginTop: 10 }}>
          <select aria-label="Your decision" value={urgency} onChange={(e) => setUrgency(e.target.value)}>
            {["routine", "soon", "urgent", "immediate"].map((u) => <option key={u} value={u}>{words(u)}</option>)}</select>
          <Button kind="primary" onClick={save}>Save as my triage</Button></div></>}
    </Card>
  );
}

export function DraftButtons({ encounterId, reload }) {
  const [summary, draftSummary] = useAgent("encounter_summary", { encounter_id: encounterId });
  const [discharge, draftDischarge] = useAgent("discharge_summary", { encounter_id: encounterId });
  return (
    <>
      <div className="row">
        <Button onClick={() => draftSummary().then(reload)}>Draft encounter summary</Button>
        <Button onClick={() => draftDischarge().then(reload)}>Draft discharge summary</Button></div>
      {(summary || discharge) && <p className="hint">The draft is in your Approvals. Each line names the record it came from.</p>}
    </>
  );
}

export function SafetyCheck({ prescriptionId, onResult }) {
  const stored = useData(`/agent-results/medication_check/${prescriptionId}`);
  const [fresh, check] = useAgent("medication_check", { prescription_id: prescriptionId });
  const result = fresh ?? stored.data;
  const warnings = result?.data?.warnings;
  useEffect(() => { onResult(warnings?.map((w) => w.message) ?? []); }, [warnings]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div style={{ margin: "16px 0" }}>
      <div className="card-head"><h3 style={{ margin: 0 }}>Safety check</h3><Button onClick={() => check()}>Check again</Button></div>
      {!result && <p className="empty">{stored.loading ? "Loading…" : "Not checked yet."}</p>}
      {warnings?.length === 0 && <p>{result.reply}</p>}
      {warnings?.length > 0 && <Table rows={warnings} columns={[
        ["Severity", (w) => <Tag value={["contraindicated", "major"].includes(w.severity) ? "failed" : "waiting"}>{words(w.severity)}</Tag>],
        ["Warning", (w) => w.message], ["Source", (w) => <span className="hint">{w.source}</span>]]} />}
      {result && <AiNote />}
    </div>
  );
}

export function BillExplanation({ invoiceId }) {
  const [result, explain] = useAgent("explain_bill", { invoice_id: invoiceId });
  return (
    <div style={{ margin: "14px 0" }}>
      <Button onClick={() => explain()}>Explain this bill</Button>
      {result && <><p className="prose" style={{ marginTop: 12 }}>{result.reply}</p><AiNote /></>}
    </div>
  );
}

export function ClaimAgent({ invoiceId, documents, code }) {
  const [result, check] = useAgent("claim_precheck", { invoice_id: invoiceId });
  if (getSession().role !== "billing_officer") return null;
  return (
    <div style={{ margin: "12px 0" }}>
      <Button onClick={() => check("", { documents, ...(code && { diagnosis_code: code }) })}>Ask the billing agent</Button>
      {result && <div className="notice" style={{ marginTop: 12 }}>{result.reply}{result.approval_id && " It is in your Approvals."}</div>}
    </div>
  );
}

export function DailyBrief() {
  const [result, write] = useAgent("operations_brief");
  return (
    <Card title="Daily brief" actions={<Button kind="primary" onClick={() => write()}>Write brief</Button>}>
      {!result && <p className="empty">Covers occupancy, waiting times, no-show risk and stock.</p>}
      {result && <>
        {result.data.warnings.length > 0 && <div className="notice bad"><strong>Surge warnings</strong><ul>{result.data.warnings.map((w) => <li key={w}>{w}</li>)}</ul></div>}
        <Table rows={result.data.points} columns={[["Point", (p) => p.text], ["Query", (p) => <Tag>{words(p.query)}</Tag>]]} />
        {result.data.recommendations.length > 0 && <><h3>Suggestions</h3><ul>{result.data.recommendations.map((r) => <li key={r}>{r}</li>)}</ul></>}
        <AiNote /></>}
    </Card>
  );
}

export function AgentRuns() {
  const list = useData("/agent-tasks/runs", 15000);
  return (
    <Card title="Recent agent runs">
      <Table source={list} empty="No runs yet." columns={[
        ["When", (r) => dateTime(r.at)], ["Agent", (r) => words(r.agent)], ["Task", (r) => words(r.intent)],
        ["Seconds", (r) => (r.duration_ms / 1000).toFixed(1)], ["Tokens", (r) => r.tokens_in + r.tokens_out],
        ["Status", (r) => <Tag value={r.status} />]]} />
    </Card>
  );
}
