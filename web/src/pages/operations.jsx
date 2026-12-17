// Beds, billing, administration and platform workspaces.
import { useState } from "react";
import { dateTime, getSession, money, openFile, post, useData, useNames, words } from "../api";
import { Button, Card, Form, Page, Table, Tag, useAction } from "../ui";
import { AgentRuns, BillExplanation, ClaimAgent, DailyBrief } from "./agents";
import { PatientSearch } from "./desk";

export function Occupancy() {
  const wards = useData("/wards/occupancy", 15000);
  return (
    <Card title="Bed occupancy">
      <Table source={wards} columns={[
        ["Ward", (w) => w.name], ["Occupied", (w) => `${w.occupied} of ${w.beds}`],
        ["", (w) => <div className={`meter ${w.ratio >= 0.9 ? "full" : ""}`} role="img" aria-label={`${Math.round(w.ratio * 100)} percent`}>
          <i style={{ width: `${w.ratio * 100}%` }} /></div>],
        ["Occupancy", (w) => `${Math.round(w.ratio * 100)}%`]]} />
    </Card>
  );
}

export function Beds() {
  const act = useAction();
  const [patient, setPatient] = useState(null);
  const [moving, setMoving] = useState(null);
  const admissions = useData("/admissions?size=100", 15000);
  const wards = useData("/wards/occupancy");
  const free = useData(moving ? "/beds?status=free" : null);
  const names = useNames(admissions.items);
  const change = (path, body, done) => act(() => post(path, body), done).then((ok) => { admissions.reload(); wards.reload(); return ok; });
  return (
    <Page title="Beds and admissions">
      <Occupancy key={admissions.data?.total} />
      <Card title="Admitted patients">
        <Table source={admissions} empty="Nobody is admitted." columns={[
          ["Patient", (a) => names[a.patient_id] ?? a.patient_id], ["Bed", (a) => a.bed_id], ["Since", (a) => dateTime(a.admitted_at)],
          ["", (a) => <div className="row">
            <Button onClick={() => setMoving(a)}>Transfer</Button>
            <Button kind="primary" onClick={() => change(`/admissions/${a.id}/discharge`, {}, "Patient discharged")}>Discharge</Button>
            <Button kind="danger" onClick={() => change(`/admissions/${a.id}/cancel`, {}, "Admission cancelled")}>Undo admission</Button></div>]]} />
        {moving && <>
          <h3>Transfer {names[moving.patient_id] ?? moving.patient_id}</h3>
          <Form key={moving.id} submit="Transfer" fields={[{ name: "bed_id", label: "New bed", options: free.items.map((b) => [b.id, b.id]) }]}
            onSubmit={(v) => change(`/admissions/${moving.id}/transfer`, v, "Patient transferred").then((ok) => { if (ok) setMoving(null); return ok; })} /></>}
      </Card>
      <Card title="Admit a patient">
        <PatientSearch onSelect={setPatient} selected={patient?.id} />
        {patient && <>
          <h3>Admit {patient.name}</h3>
          <Form submit="Admit patient" fields={[{ name: "ward", label: "Ward",
            options: wards.items.map((w) => [w.ward, `${w.name} (${w.beds - w.occupied} not occupied)`]) }]}
            onSubmit={(v) => change("/admissions", { ...v, patient_id: patient.id }, "Patient admitted").then((ok) => { if (ok) setPatient(null); return ok; })} /></>}
      </Card>
    </Page>
  );
}

export function Billing() {
  const act = useAction();
  const [patient, setPatient] = useState(null);
  const [open, setOpen] = useState(null);
  const invoices = useData("/invoices?size=50", 15000);
  const charges = useData(patient ? `/charges?patient_id=${patient.id}` : null);
  const names = useNames(invoices.items);
  return (
    <Page title="Invoices">
      {open && <Invoice id={open} close={() => { setOpen(null); invoices.reload(); }} />}
      <Card title="Create an invoice">
        <PatientSearch onSelect={setPatient} selected={patient?.id} />
        {patient && <>
          <h3>Open charges for {patient.name}</h3>
          <Table source={charges} empty="No open charges." columns={[
            ["Item", (c) => c.description], ["Quantity", (c) => c.quantity], ["Amount", (c) => money(c.amount)], ["Status", (c) => <Tag value={c.status} />]]} />
          {charges.items.length > 0 && <Button kind="primary" onClick={() => act(() => post("/invoices", { patient_id: patient.id }), "Invoice created")
            .then((i) => { if (i) { setOpen(i.id); setPatient(null); invoices.reload(); } })}>Create invoice</Button>}</>}
      </Card>
      <Card title="Recent invoices">
        <Table source={invoices} onRow={(i) => setOpen(i.id)} selected={open} empty="No invoices yet." columns={[
          ["Invoice", (i) => i.id], ["Patient", (i) => names[i.patient_id] ?? i.patient_id], ["Type", (i) => i.type.toUpperCase()],
          ["Total", (i) => money(i.total)], ["Balance", (i) => money(i.total - i.paid)], ["Status", (i) => <Tag value={i.status} />]]} />
      </Card>
    </Page>
  );
}

const DOCUMENTS = ["id_proof", "insurance_card", "discharge_summary", "admission_note", "lab_reports", "prescription"];

function Invoice({ id, close }) {
  const act = useAction();
  const source = useData(`/invoices/${id}`);
  const [provided, setProvided] = useState([]);
  const [code, setCode] = useState("");
  const [check, setCheck] = useState(null);
  const invoice = source.data;
  if (!invoice) return <Card title={id}><p className="empty">{source.error ?? "Loading…"}</p></Card>;
  const balance = invoice.total - invoice.paid;
  const claim = { invoice_id: id, documents: provided, ...(code && { diagnosis_code: code }) };
  const canEdit = getSession().role === "billing_officer";
  return (
    <Card title={`Invoice ${id}`} actions={<div className="row">
      <Tag value={invoice.status} /><Button onClick={() => act(() => openFile(`/invoices/${id}/pdf`))}>Open PDF</Button><Button onClick={close}>Close</Button></div>}>
      <Table rows={invoice.items} columns={[["Item", (c) => c.description], ["Quantity", (c) => c.quantity],
        ["Rate", (c) => money(c.unit_price)], ["Amount", (c) => money(c.amount)]]} />
      <p><strong>Total {money(invoice.total)}</strong>, balance {money(balance)}</p>
      <BillExplanation invoiceId={id} />
      {canEdit && balance > 0 && <>
        <h3>Record a payment</h3>
        <Form key={balance} submit="Record payment" fields={[
          { name: "amount", label: "Amount", type: "number", step: "0.01", min: 0.01, max: balance, value: balance },
          { name: "method", label: "Method", options: ["cash", "card", "upi", "insurance"].map((m) => [m, m === "upi" ? "UPI" : words(m)]) }]}
          onSubmit={(v) => act(() => post(`/invoices/${id}/payments`, v), "Payment recorded").then((ok) => { source.reload(); return ok; })} /></>}
      <h3>Insurance claim</h3>
      {invoice.claim ? <p>Claim {invoice.claim.id} <Tag value={invoice.claim.status} /> Reference {invoice.claim.insurer_reference}</p> : <>
        <div className="row">{DOCUMENTS.map((d) => (
          <label key={d} className="check"><input type="checkbox" checked={provided.includes(d)} onChange={(e) => {
            setCheck(null); setProvided(e.target.checked ? [...provided, d] : provided.filter((x) => x !== d)); }} />{words(d)}</label>))}</div>
        <div className="row" style={{ margin: "12px 0" }}>
          <input aria-label="Diagnosis code" placeholder="Diagnosis code, e.g. J18.9" value={code} onChange={(e) => { setCode(e.target.value); setCheck(null); }} />
          <Button onClick={async () => setCheck((await act(() => post("/claims/precheck", claim))) ?? null)}>Check claim</Button>
          {canEdit && check?.ready && <Button kind="primary" onClick={() => act(() => post("/claims", claim), "Claim submitted").then(source.reload)}>Submit claim</Button>}
        </div>
        <ClaimAgent invoiceId={id} documents={provided} code={code} />
        {check?.ready && <p>Nothing is missing. The claim is ready to submit.</p>}
        {check && !check.ready && <div className="notice"><strong>Resolve before submitting</strong>
          <ul>{check.findings.map((f) => <li key={f.item}>{words(f.item)}: {f.reason}</li>)}</ul></div>}</>}
    </Card>
  );
}

export function Overview() {
  const low = useData("/stock?low_only=true");
  return (
    <Page title="Hospital overview">
      <DailyBrief />
      <Occupancy />
      <Card title="Medicines to reorder">
        <Table source={low} empty="All medicines are above their reorder level." columns={[
          ["Medicine", (d) => `${d.name} ${d.strength}`], ["In stock", (d) => d.stock], ["Reorder at", (d) => d.reorder_level]]} />
      </Card>
    </Page>
  );
}

const SERVICES = ["patient", "identity", "doctor_staff", "appointment", "emr", "lab", "pharmacy", "billing", "bed_ward", "notification", "agents"];
const ServicePicker = ({ value, onChange }) => (
  <select aria-label="Service" value={value} onChange={(e) => onChange(e.target.value)}>
    {SERVICES.map((s) => <option key={s} value={s}>{words(s)}</option>)}
  </select>
);

export function Audit() {
  const [service, setService] = useState("patient");
  const [denied, setDenied] = useState(false);
  const list = useData(`/operations/${service}/audit?size=50${denied ? "&outcome=denied" : ""}`);
  return (
    <Page title="Audit trail" hint="Every read and change of restricted data. Records can't be edited or deleted."
      actions={<><ServicePicker value={service} onChange={setService} />
        <label className="check"><input type="checkbox" checked={denied} onChange={(e) => setDenied(e.target.checked)} />Denied only</label></>}>
      <Card>
        <Table source={list} empty="No records." columns={[
          ["When", (a) => dateTime(a.at)], ["Who", (a) => `${a.user_id} (${words(a.user_role)})`], ["Action", (a) => words(a.action)],
          ["Record", (a) => `${words(a.resource)} ${a.resource_id}`], ["Purpose", (a) => words(a.purpose)], ["Outcome", (a) => <Tag value={a.outcome} />]]} />
      </Card>
    </Page>
  );
}

export function Platform() {
  const act = useAction();
  const [service, setService] = useState("billing");
  const status = useData("/platform/status", 15000);
  const failed = useData(`/operations/${service}/failed-work`);
  return (
    <Page title="Platform" hint="Service health and work that needs a person.">
      <Card title="Services" actions={<Button onClick={status.reload}>Refresh</Button>}>
        <Table source={status} columns={[["Service", (s) => words(s.service)], ["Status", (s) => <Tag value={s.status} />]]} />
      </Card>
      <AgentRuns />
      <Card title="Failed work" actions={<ServicePicker value={service} onChange={setService} />}>
        <Table source={failed} empty="No open failures." columns={[
          ["When", (f) => dateTime(f.created_at)], ["Kind", (f) => words(f.kind)], ["Reference", (f) => f.reference], ["Code", (f) => f.error_code],
          ["", (f) => f.can_redrive && <Button onClick={() => act(() => post(`/operations/${service}/failed-work/${f.id}/redrive`), "Event replayed").then(failed.reload)}>Replay</Button>]]} />
      </Card>
    </Page>
  );
}
