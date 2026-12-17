// Doctor, nurse, lab and pharmacy workspaces.
import { useState } from "react";
import { dateTime, getSession, post, useData, useNames, words } from "../api";
import { DraftButtons, SafetyCheck, TriagePanel } from "./agents";
import { Button, Card, Facts, Form, Page, Table, Tag, useAction } from "../ui";

const VITALS = [
  ["temperature_c", "Temperature (°C)", 0.1], ["pulse", "Pulse (per minute)"], ["systolic", "Systolic (mmHg)"],
  ["diastolic", "Diastolic (mmHg)"], ["respiratory_rate", "Breaths per minute"], ["spo2", "Oxygen saturation (%)"]];

const VitalsForm = ({ id, done }) => {
  const act = useAction();
  return (
    <Form submit="Save vitals" fields={VITALS.map(([name, label, step]) => ({ name, label, type: "number", step: step ?? 1 }))}
      onSubmit={(v) => act(() => post(`/encounters/${id}/vitals`, v), "Vitals saved").then((ok) => { done(); return ok; })} />
  );
};

export function Encounters() {
  const doctor = getSession().role === "doctor";
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(null);
  const list = useData(`/encounters?size=50${doctor ? "&mine=true" : ""}${status && `&status=${status}`}`, 15000);
  const names = useNames(list.items);
  if (open) return <Encounter id={open.id} name={names[open.patient_id] ?? open.patient_id} back={() => { setOpen(null); list.reload(); }} />;
  return (
    <Page title={doctor ? "Consultations" : "Patients in clinic"} hint="A visit appears here when the patient checks in."
      actions={
        <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All visits</option><option value="waiting">Waiting</option>
          <option value="in_progress">In progress</option><option value="closed">Closed</option>
        </select>}>
      <Card>
        <Table source={list} onRow={setOpen} empty="No visits to show." columns={[
          ["Patient", (e) => names[e.patient_id] ?? e.patient_id], ["Department", (e) => words(e.department)],
          ["Checked in", (e) => dateTime(e.checked_in_at)], ["Status", (e) => <Tag value={e.status} />]]} />
      </Card>
    </Page>
  );
}

function Encounter({ id, name, back }) {
  const act = useAction();
  const doctor = getSession().role === "doctor";
  const source = useData(`/encounters/${id}`, 10000);
  const tests = useData("/lab/tests");
  const drugs = useData(doctor ? "/stock?size=100" : null);
  const e = source.data;
  const header = <Button onClick={back}>Back to list</Button>;
  if (!e) return <Page title={name} actions={header}><p className="empty">{source.error ?? "Loading…"}</p></Page>;

  const change = (path, body, done) => act(() => post(path, body), done).then((ok) => { source.reload(); return ok; });
  const active = e.status === "in_progress";
  const testName = Object.fromEntries(tests.items.map((t) => [t.code, t.name]));
  const drugName = Object.fromEntries(drugs.items.map((d) => [d.id, `${d.name} ${d.strength}`]));
  const latest = e.vitals.at(-1);
  const note = e.notes[0];

  return (
    <Page title={name} hint={`${words(e.department)}, checked in ${dateTime(e.checked_in_at)}`} actions={<>
      <Tag value={e.status} />{header}
      {doctor && e.status === "waiting" && <Button kind="primary" onClick={() => change(`/encounters/${id}/start`, {}, "Consultation started")}>Start consultation</Button>}
      {doctor && active && <Button kind="primary" onClick={() => change(`/encounters/${id}/close`, {}, "Consultation closed")}>Close consultation</Button>}
    </>}>
      {e.allergies.length > 0 && (
        <div className="notice bad"><strong>Allergies: </strong>
          {e.allergies.map((a) => `${words(a.substance)} (${a.severity})`).join(", ")}</div>)}
      <Card title="Vitals">
        {latest ? <Facts items={VITALS.map(([key, label]) => [label, latest[key]])} /> : <p className="empty">Not recorded yet.</p>}
        {e.status !== "closed" && <details><summary><h3 style={{ display: "inline-block" }}>Record vitals</h3></summary><VitalsForm id={id} done={source.reload} /></details>}
      </Card>
      {e.status !== "closed" && <TriagePanel encounter={e} reload={source.reload} />}
      <Card title="Notes">
        {note ? <>
          <Facts items={[["Complaints", note.complaints], ["Diagnosis", note.diagnosis], ["Plan", note.plan],
            ["Author", `${note.author}, ${dateTime(note.created_at)}`], ["Version", `${note.version} of ${e.notes.length}`]]} />
        </> : <p className="empty">No notes yet.</p>}
        {doctor && e.status !== "waiting" && <>
          <h3>{note ? "Amend notes" : "Write notes"}</h3>
          <Form key={note?.id} submit={note ? "Save amendment" : "Save notes"} reset={false} fields={[
            { name: "complaints", label: "Complaints", type: "textarea", value: note?.complaints },
            { name: "diagnosis", label: "Diagnosis", type: "textarea", rows: 2, value: note?.diagnosis },
            { name: "plan", label: "Plan", type: "textarea", value: note?.plan },
            ...(note ? [{ name: "amendment_reason", label: "Reason for the amendment", wide: true }] : [])]}
            onSubmit={(v) => change(`/encounters/${id}/notes`, v, "Notes saved")} />
        </>}
      </Card>
      <Card title="Lab tests">
        <Table rows={e.orders} empty="No tests ordered." columns={[
          ["Order", (o) => o.id], ["Tests", (o) => o.tests.map((t) => testName[t] ?? t).join(", ")],
          ["Results", (o) => (o.results.length ? o.results.map((r) => (
            <Tag key={r.result_ref} value={r.abnormal ? "high" : "normal"}>{r.test} {r.abnormal ? "abnormal" : "normal"}</Tag>)) : "Waiting")]]} />
        {e.orders.filter((o) => o.results.length === o.tests.length).map((o) => <OrderResults key={o.id} id={o.id} />)}
        {doctor && active && <>
          <h3>Order a test</h3>
          <Form submit="Order test" fields={[{ name: "test", label: "Test", options: tests.items.map((t) => [t.code, t.name]) }]}
            onSubmit={(v) => change(`/encounters/${id}/orders`, { tests: [v.test] }, "Test ordered")} />
        </>}
      </Card>
      <Card title="Prescriptions">
        <Table rows={e.prescriptions} empty="Nothing prescribed." columns={[
          ["Medicine", (p) => p.items.map((i) => <div key={i.drug_id}>{drugName[i.drug_id] ?? i.drug_id}</div>)],
          ["Instructions", (p) => p.items.map((i) => <div key={i.drug_id}>{i.dose}, {i.frequency}, {i.days} days</div>)],
          ["Status", (p) => <Tag value={p.status} />]]} />
        {doctor && active && <>
          <h3>Prescribe a medicine</h3>
          <Form submit="Send to pharmacy" fields={[
            { name: "drug_id", label: "Medicine", options: drugs.items.map((d) => [d.id, `${d.name} ${d.strength}`]) },
            { name: "dose", label: "Dose" }, { name: "frequency", label: "How often" },
            { name: "days", label: "Days", type: "number", min: 1, max: 90 },
            { name: "quantity", label: "Quantity", type: "number", min: 1, max: 300 }]}
            onSubmit={(v) => change("/prescriptions", { encounter_id: id, items: [v] }, "Prescription sent to pharmacy")} />
        </>}
      </Card>
      <Documents encounter={e} doctor={doctor} change={change} reload={source.reload} />
      <Card title="Add an allergy">
        <Form submit="Add allergy" fields={[{ name: "substance", label: "Substance" },
          { name: "severity", label: "Severity", options: ["mild", "moderate", "severe"].map((s) => [s, words(s)]) }]}
          onSubmit={(v) => change("/allergies", { ...v, patient_id: e.patient_id }, "Allergy recorded")} />
      </Card>
    </Page>
  );
}

function Review({ item, content, path, labels, change }) {
  const [text, setText] = useState(content);
  return (
    <div className="field">
      <label htmlFor={item.id}>Edit before you sign off</label>
      <textarea id={item.id} rows={7} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row">
        <Button kind="primary" onClick={() => change(path, { decision: "approve", content: text }, labels[1])}>{labels[0]}</Button>
        <Button kind="danger" onClick={() => change(path, { decision: "reject" }, "Draft rejected")}>Reject</Button>
      </div>
    </div>
  );
}

function OrderResults({ id }) {
  const act = useAction();
  const doctor = getSession().role === "doctor";
  const order = useData(`/lab/orders/${id}`);
  if (!order.data) return null;
  const change = (path, body, done) => act(() => post(path, body), done).then((ok) => { order.reload(); return ok; });
  const current = order.data.explanations.find((x) => x.status !== "rejected");
  return (
    <>
      <h3>Values for {id}</h3>
      <Table rows={order.data.results} columns={[
        ["Test", (r) => r.name], ["Value", (r) => `${r.value} ${r.unit}`], ["Range", (r) => `${r.low} to ${r.high}`],
        ["Flag", (r) => <Tag value={r.flag} />]]} />
      {doctor && !current && <>
        <h3>Explain to the patient</h3>
        <Form submit="Save draft" fields={[{ name: "content", label: "Explanation in plain language", type: "textarea" }]}
          onSubmit={(v) => change(`/lab/orders/${id}/explanation`, v, "Draft saved")} /></>}
      {doctor && current?.status === "draft" && current.ai_generated && <p className="hint">An AI-generated explanation is waiting in your Approvals.</p>}
      {doctor && current?.status === "draft" && !current.ai_generated && <Review item={current} content={current.content} change={change}
        path={`/lab/explanations/${current.id}/review`} labels={["Release to patient", "Released to the patient"]} />}
      {current?.status === "released" && <p className="hint">Released to the patient {dateTime(current.reviewed_at)}.</p>}
    </>
  );
}

function Documents({ encounter, doctor, change, reload }) {
  return (
    <Card title="Summaries">
      {!encounter.documents.length && <p className="empty">No summary yet.</p>}
      {encounter.documents.map((d) => (
        <div key={d.id}>
          <h3>{words(d.kind)} <Tag value={d.status} /> {d.ai_generated && <Tag>AI-generated draft</Tag>}</h3>
          {doctor && d.status === "draft" && !d.ai_generated
            ? <Review item={d} content={d.content} change={change} path={`/documents/${d.id}/review`} labels={["Approve", "Summary approved"]} />
            : <p className="prose">{d.content}</p>}
        </div>))}
      {doctor && encounter.status !== "waiting" && <>
        <h3>Prepare with the documentation agent</h3>
        <DraftButtons encounterId={encounter.id} reload={reload} />
        <h3>Write a summary</h3>
        <Form submit="Save draft" fields={[
          { name: "kind", label: "Type", options: [["encounter_summary", "Encounter summary"], ["discharge_summary", "Discharge summary"]] },
          { name: "content", label: "Summary", type: "textarea", rows: 5 }]}
          onSubmit={(v) => change("/documents", { ...v, encounter_id: encounter.id }, "Draft saved")} /></>}
    </Card>
  );
}

export function CriticalAlerts() {
  const act = useAction();
  const list = useData("/lab/critical-alerts", 5000);
  const names = useNames(list.items);
  return (
    <Page title="Critical results" hint="Acknowledge each alert within 10 minutes.">
      <Card>
        <Table source={list} empty="No critical results." columns={[
          ["Patient", (a) => names[a.patient_id] ?? a.patient_id], ["Test", (a) => a.test], ["Value", (a) => a.value],
          ["Raised", (a) => dateTime(a.created_at)], ["Status", (a) => <Tag value={a.status === "sent" ? "failed" : a.status}>{a.status === "sent" ? "Needs action" : words(a.status)}</Tag>],
          ["", (a) => !a.acknowledged_at && <Button kind="primary" onClick={() =>
            act(() => post(`/lab/critical-alerts/${a.id}/acknowledge`), "Alert acknowledged").then(list.reload)}>Acknowledge</Button>]]} />
      </Card>
    </Page>
  );
}

export function LabOrders() {
  const act = useAction();
  const [status, setStatus] = useState("ordered");
  const [open, setOpen] = useState(null);
  const list = useData(`/lab/orders?size=50&status=${status}`, 10000);
  const tests = useData("/lab/tests");
  const names = useNames(list.items);
  const info = Object.fromEntries(tests.items.map((t) => [t.code, t]));
  return (
    <Page title="Lab orders" actions={
      <select aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setOpen(null); }}>
        <option value="ordered">To collect</option><option value="collected">To enter</option><option value="completed">Completed</option>
      </select>}>
      {open && (
        <Card title={`Results for ${open.id}`} actions={<Button onClick={() => setOpen(null)}>Close</Button>}>
          <Form key={open.id} submit="Save results" fields={open.tests.map((t) => ({
            name: t, type: "number", step: "any", min: 0,
            label: info[t] ? `${info[t].name} (${info[t].unit}), usual ${info[t].low} to ${info[t].high}` : t }))}
            onSubmit={(v) => act(() => post(`/lab/orders/${open.id}/results`, {
              results: Object.entries(v).map(([test, value]) => ({ test, value })) }), "Results saved")
              .then((ok) => { if (ok) { setOpen(null); list.reload(); } return ok; })} />
        </Card>)}
      <Card>
        <Table source={list} empty="No orders in this state." columns={[
          ["Order", (o) => o.id], ["Patient", (o) => names[o.patient_id] ?? o.patient_id],
          ["Tests", (o) => o.tests.map((t) => info[t]?.name ?? t).join(", ")], ["Ordered", (o) => dateTime(o.ordered_at)],
          ["", (o) => (o.status === "ordered"
            ? <Button kind="primary" onClick={() => act(() => post(`/lab/orders/${o.id}/collect`), "Sample collected").then(list.reload)}>Collect sample</Button>
            : o.status === "collected" ? <Button kind="primary" onClick={() => setOpen(o)}>Enter results</Button> : <Tag value="completed" />)]]} />
      </Card>
    </Page>
  );
}

export function PharmacyQueue() {
  const [status, setStatus] = useState("pending");
  const [open, setOpen] = useState(null);
  const list = useData(`/pharmacy/queue?size=50&status=${status}`, 10000);
  const names = useNames(list.items);
  return (
    <Page title="Prescriptions" actions={
      <select aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setOpen(null); }}>
        {["pending", "verified", "dispensed", "rejected"].map((s) => <option key={s} value={s}>{words(s)}</option>)}
      </select>}>
      {open && <Prescription entry={open} name={names[open.patient_id]} done={() => { setOpen(null); list.reload(); }} />}
      <Card>
        <Table source={list} onRow={setOpen} empty="No prescriptions in this state." columns={[
          ["Prescription", (q) => q.prescription_id], ["Patient", (q) => names[q.patient_id] ?? q.patient_id],
          ["Medicines", (q) => q.items.length], ["Received", (q) => dateTime(q.received_at)],
          ["Status", (q) => <Tag value={q.status} />]]} />
      </Card>
    </Page>
  );
}

function Prescription({ entry, name, done }) {
  const [warnings, setWarnings] = useState([]);
  const act = useAction();
  const rx = useData(`/prescriptions/${entry.prescription_id}`);
  const allergies = useData(`/allergies?patient_id=${entry.patient_id}`);
  const stock = useData("/stock?size=100");
  const drug = Object.fromEntries(stock.items.map((d) => [d.id, d]));
  const verify = (body, message) => act(() => post(`/pharmacy/queue/${entry.prescription_id}/verify`, body), message)
    .then((ok) => { if (ok) done(); return ok; });
  return (
    <Card title={`${entry.prescription_id}, ${name ?? entry.patient_id}`} actions={<Button onClick={done}>Close</Button>}>
      {allergies.items.length > 0 && <div className="notice bad"><strong>Allergies: </strong>
        {allergies.items.map((a) => `${words(a.substance)} (${a.severity})`).join(", ")}</div>}
      <Table source={rx} rows={rx.data?.items ?? []} columns={[
        ["Medicine", (i) => (drug[i.drug_id] ? `${drug[i.drug_id].name} ${drug[i.drug_id].strength}` : i.drug_id)],
        ["Instructions", (i) => `${i.dose}, ${i.frequency}, ${i.days} days`], ["Quantity", (i) => i.quantity],
        ["In stock", (i) => drug[i.drug_id]?.stock ?? "–"]]} />
      <SafetyCheck prescriptionId={entry.prescription_id} onResult={setWarnings} />
      {entry.decision_reason && <p className="hint">Reason recorded: {entry.decision_reason}</p>}
      {entry.status === "pending" && <>
        <p className="row" style={{ margin: "14px 0" }}><Button kind="primary" disabled={warnings.length > 0} onClick={() => verify({ decision: "approve" }, "Prescription verified")}>Verify, no concerns</Button></p>
        <h3>There is a concern</h3>
        <Form submit="Record decision" fields={[
          { name: "decision", label: "Decision", options: [["override", "Continue with a reason"], ["reject", "Reject and return to doctor"]] },
          { name: "reason", label: "Reason", wide: true }]}
          onSubmit={(v) => verify({ ...v, warnings }, "Decision recorded")} /></>}
      {entry.status === "verified" && <p className="row" style={{ marginTop: 14 }}>
        <Button kind="primary" onClick={() => act(() => post("/dispense", { prescription_id: entry.prescription_id }), "Medicines dispensed").then((ok) => ok && done())}>Dispense</Button></p>}
    </Card>
  );
}

export function Stock() {
  const act = useAction();
  const list = useData("/stock?size=100", 20000);
  const canReceive = getSession().role === "pharmacist";
  return (
    <Page title="Stock">
      <Card>
        <Table source={list} columns={[
          ["Medicine", (d) => `${d.name} ${d.strength}`], ["In stock", (d) => d.stock], ["Reorder at", (d) => d.reorder_level],
          ["Level", (d) => <Tag value={d.low ? "failed" : "ok"}>{d.low ? "Low" : "Fine"}</Tag>]]} />
      </Card>
      {canReceive && <Card title="Receive stock">
        <Form submit="Add to stock" fields={[{ name: "drug", label: "Medicine", options: list.items.map((d) => [d.id, `${d.name} ${d.strength}`]) },
          { name: "quantity", label: "Quantity", type: "number", min: 1 }]}
          onSubmit={(v) => act(() => post(`/stock/${v.drug}/receive`, { quantity: v.quantity }), "Stock updated").then((ok) => { list.reload(); return ok; })} />
      </Card>}
    </Page>
  );
}
