// Patient portal, reception desk and messages.
import { useState } from "react";
import { dateTime, day, getSession, money, openFile, post, put, time, useData, useNames, words } from "../api";
import { Button, Card, Facts, Form, Page, Table, Tag, useAction } from "../ui";

const useDoctors = () => Object.fromEntries(useData("/doctors?size=100").items.map((d) => [d.id, d.name]));

export function SlotPicker({ onPick, label }) {
  const [department, setDepartment] = useState("");
  const [on, setOn] = useState(day(1));
  const [slot, setSlot] = useState(null);
  const departments = useData("/departments");
  const slots = useData(department ? `/appointments/slots?department=${department}&on=${on}` : null);
  const doctors = useDoctors();
  const confirm = async () => {
    if (await onPick(slot, department)) setSlot(null);
    slots.reload();
  };
  return (
    <>
      <div className="row">
        <select aria-label="Department" value={department} onChange={(e) => { setDepartment(e.target.value); setSlot(null); }}>
          <option value="" disabled>Choose a department</option>
          {departments.items.map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
        </select>
        <input aria-label="Date" type="date" value={on} min={day()} max={day(20)}
          onChange={(e) => { setOn(e.target.value); setSlot(null); }} />
      </div>
      {slots.error && <div className="notice bad">{slots.error}</div>}
      {department && !slots.loading && !slots.error && !slots.items.length && (
        <p className="empty">No free slots on this day. Try another date or join the waiting list.</p>
      )}
      <div className="slots">
        {slots.items.map((s) => (
          <button type="button" key={s.id} className="button slot" aria-pressed={slot === s.id} onClick={() => setSlot(s.id)}>
            {time(s.starts_at)}<small>{doctors[s.doctor_id] ?? s.doctor_id}</small>
          </button>
        ))}
      </div>
      {slot && <p className="row" style={{ marginTop: 14 }}><Button kind="primary" onClick={confirm}>{label}</Button></p>}
    </>
  );
}

export function MyAppointments() {
  const act = useAction();
  const { patient_id } = getSession();
  const list = useData("/appointments?size=50");
  const waiting = useData("/waiting-list");
  const departments = useData("/departments");
  const doctors = useDoctors();
  const [moving, setMoving] = useState(null);

  const book = (slot_id) =>
    act(() => (moving
      ? put(`/appointments/${moving.id}`, { action: "reschedule", slot_id })
      : post("/appointments", { patient_id, slot_id })), moving ? "Appointment moved" : "Appointment booked")
      .then((ok) => { if (ok) { setMoving(null); list.reload(); waiting.reload(); } return ok; });

  return (
    <Page title="Appointments" hint="Book, move or cancel a visit.">
      <Card title={moving ? `Move your ${dateTime(moving.starts_at)} visit` : "Book a visit"}
        actions={moving && <Button onClick={() => setMoving(null)}>Keep current time</Button>}>
        <SlotPicker key={moving?.id} label={moving ? "Move to this slot" : "Book this slot"} onPick={book} />
      </Card>
      <Card title="Your visits">
        <Table source={list} empty="You have no visits. Book one above." columns={[
          ["When", (a) => dateTime(a.starts_at)],
          ["Department", (a) => words(a.department)],
          ["Doctor", (a) => doctors[a.doctor_id] ?? a.doctor_id],
          ["Status", (a) => <Tag value={a.status} />],
          ["", (a) => a.status === "booked" && (
            <div className="row">
              <Button onClick={() => setMoving(a)}>Move</Button>
              <Button kind="danger" onClick={() => act(() => put(`/appointments/${a.id}`, { action: "cancel" }),
                "Appointment cancelled").then(list.reload)}>Cancel visit</Button>
            </div>
          )],
        ]} />
      </Card>
      <Card title="Waiting list">
        <Table source={waiting} empty="You are not on a waiting list." columns={[
          ["Department", (w) => words(w.department)], ["Status", (w) => <Tag value={w.status} />],
          ["", (w) => w.status === "offered" && (
            <Button kind="primary" onClick={() => book(w.offered_slot_id)}>Book offered slot</Button>)],
        ]} />
        <h3>Join a waiting list</h3>
        <Form submit="Join waiting list" fields={[{ name: "department", label: "Department",
          options: departments.items.map((d) => [d.code, d.name]) }]}
          onSubmit={(v) => act(() => post("/waiting-list", { ...v, patient_id }), "Added to the waiting list")
            .then((ok) => { waiting.reload(); return ok; })} />
      </Card>
    </Page>
  );
}

export function MyRecords() {
  const { patient_id } = getSession();
  const orders = useData("/lab/orders");
  const documents = useData(`/documents?patient_id=${patient_id}`);
  return (
    <Page title="Results and summaries" hint="Shown after your doctor has reviewed them.">
      {!orders.loading && !orders.items.length && <Card title="Lab results"><p className="empty">No released results yet.</p></Card>}
      {orders.items.map((o) => (
        <Card key={o.id} title={`Lab results, ${dateTime(o.completed_at)}`}>
          <p className="prose">{o.explanations[0]?.content}</p>
          {o.explanations[0]?.ai_generated && <p className="hint">Drafted by AI and approved by your doctor.</p>}
          <h3>Values</h3>
          <Table rows={o.results} columns={[
            ["Test", (r) => r.name], ["Value", (r) => `${r.value} ${r.unit}`],
            ["Usual range", (r) => `${r.low} to ${r.high}`], ["Flag", (r) => <Tag value={r.flag} />]]} />
        </Card>
      ))}
      {documents.items.map((d) => (
        <Card key={d.id} title={words(d.kind)} actions={<Tag value={d.status} />}>
          <p className="prose">{d.content}</p>
        </Card>
      ))}
    </Page>
  );
}

export function MyBills() {
  const act = useAction();
  const invoices = useData("/invoices");
  return (
    <Page title="Bills" hint="Pay at the billing counter.">
      <Card>
        <Table source={invoices} empty="You have no bills." columns={[
          ["Invoice", (i) => i.id], ["Date", (i) => dateTime(i.created_at)], ["Total", (i) => money(i.total)],
          ["Balance", (i) => money(i.total - i.paid)], ["Status", (i) => <Tag value={i.status} />],
          ["", (i) => <Button onClick={() => act(() => openFile(`/invoices/${i.id}/pdf`))}>Open PDF</Button>]]} />
      </Card>
    </Page>
  );
}

export function MyDetails() {
  const act = useAction();
  const { patient_id } = getSession();
  const me = useData(`/patients/${patient_id}`);
  if (!me.data) return <Page title="My details"><p className="empty">{me.error ?? "Loading…"}</p></Page>;
  const p = me.data;
  return (
    <Page title="My details">
      <Card title={p.name}>
        <Facts items={[["Patient number", p.id], ["Date of birth", p.date_of_birth], ["Consent recorded", dateTime(p.consent_at)]]} />
        <h3>Contact details</h3>
        <Form submit="Save changes" reset={false} fields={[
          { name: "phone", label: "Phone", value: p.phone, type: "tel" },
          { name: "email", label: "Email", value: p.email ?? "", type: "email", optional: true },
          { name: "insurance_id", label: "Insurance id", value: p.insurance_id ?? "", optional: true },
          { name: "address", label: "Address", value: p.address ?? "", optional: true, wide: true }]}
          onSubmit={(v) => act(() => put(`/patients/${p.id}`, v), "Changes saved")} />
      </Card>
    </Page>
  );
}

export function Messages() {
  const list = useData("/notifications?size=50", 10000);
  const all = ["administrator", "sre"].includes(getSession().role);
  return (
    <Page title="Messages" hint={all ? "Delivery status for every message." : "Reminders and updates sent to you."}>
      <Card>
        <Table source={list} empty="No messages yet." columns={[
          ...(all ? [["To", (n) => n.recipient_id]] : []),
          ["Message", (n) => (n.urgent ? <strong>{n.message ?? words(n.template)}</strong> : n.message ?? words(n.template))],
          ["Channel", (n) => n.channel.toUpperCase()], ["Due", (n) => dateTime(n.due_at)],
          ["Status", (n) => <Tag value={n.status} />]]} />
      </Card>
    </Page>
  );
}

export function FrontDesk() {
  const act = useAction();
  const [on, setOn] = useState(day());
  const list = useData(`/appointments?size=100&on=${on}`, 15000);
  const names = useNames(list.items);
  const doctors = useDoctors();
  return (
    <Page title="Front desk" hint="Check patients in as they arrive."
      actions={<input aria-label="Date" type="date" value={on} onChange={(e) => setOn(e.target.value)} />}>
      <Card>
        <Table source={list} empty="No appointments on this day." columns={[
          ["Time", (a) => time(a.starts_at)], ["Patient", (a) => names[a.patient_id] ?? a.patient_id],
          ["Doctor", (a) => doctors[a.doctor_id] ?? a.doctor_id], ["Booked by", (a) => words(a.channel)],
          ["Status", (a) => <Tag value={a.status} />],
          ["", (a) => a.status === "booked" && (
            <div className="row">
              <Button kind="primary" onClick={() => act(() => post(`/appointments/${a.id}/checkin`), "Checked in").then(list.reload)}>Check in</Button>
              {new Date(a.starts_at) < new Date() && (
                <Button onClick={() => act(() => put(`/appointments/${a.id}`, { action: "no_show" }), "Marked as no-show").then(list.reload)}>No-show</Button>)}
              <Button kind="danger" onClick={() => act(() => put(`/appointments/${a.id}`, { action: "cancel" }), "Appointment cancelled").then(list.reload)}>Cancel visit</Button>
            </div>)]]} />
      </Card>
    </Page>
  );
}

export function PatientSearch({ onSelect, selected }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const results = useData(q ? `/patients?q=${encodeURIComponent(q)}` : null);
  return (
    <>
      <form className="row" onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); }}>
        <input aria-label="Name, phone or patient number" placeholder="Name, phone or patient number" value={text}
          onChange={(e) => setText(e.target.value)} style={{ minWidth: 260 }} />
        <button className="button">Search</button>
      </form>
      {q && <Table source={results} empty="No patient matches. Check the spelling or register a new patient."
        onRow={onSelect} selected={selected} columns={[
          ["Name", (p) => p.name], ["Number", (p) => p.id], ["Age", (p) => p.age], ["Phone", (p) => p.phone ?? "–"]]} />}
    </>
  );
}

export function Patients() {
  const act = useAction();
  const [patient, setPatient] = useState(null);
  return (
    <Page title="Patients" hint="Find or register a patient, then book the visit.">
      <Card title="Find a patient"><PatientSearch onSelect={setPatient} selected={patient?.id} /></Card>
      {patient && (
        <Card title={`Book for ${patient.name}`} actions={<Tag>{patient.id}</Tag>}>
          <SlotPicker key={patient.id} label="Book this slot"
            onPick={(slot_id) => act(() => post("/appointments", { patient_id: patient.id, slot_id }), "Appointment booked")} />
        </Card>
      )}
      <Card title="Register a patient">
        <Form submit="Register patient" fields={[
          { name: "name", label: "Full name" }, { name: "date_of_birth", label: "Date of birth", type: "date", max: day() },
          { name: "gender", label: "Gender", options: ["female", "male", "other", "undisclosed"].map((g) => [g, words(g)]) },
          { name: "phone", label: "Phone", type: "tel" }, { name: "email", label: "Email", type: "email", optional: true },
          { name: "insurance_id", label: "Insurance id", optional: true },
          { name: "address", label: "Address", optional: true, wide: true },
          { name: "consent", label: "The patient consents to the hospital storing and using this information for care", type: "checkbox" }]}
          onSubmit={(v) => act(() => post("/patients", v), "Patient registered").then((p) => { if (p) setPatient(p); return p; })} />
      </Card>
    </Page>
  );
}

export function WaitingList() {
  const list = useData("/waiting-list?size=100", 15000);
  const names = useNames(list.items);
  return (
    <Page title="Waiting list" hint="A cancelled slot is offered to the first person waiting.">
      <Card>
        <Table source={list} empty="Nobody is waiting." columns={[
          ["Patient", (w) => names[w.patient_id] ?? w.patient_id], ["Department", (w) => words(w.department)],
          ["Since", (w) => dateTime(w.created_at)], ["Status", (w) => <Tag value={w.status} />]]} />
      </Card>
    </Page>
  );
}
