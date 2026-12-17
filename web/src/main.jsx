import { Component, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { getSession, setSignOutHandler, signIn, signOut, words } from "./api";
import { Approvals, Assistant } from "./pages/agents";
import { CriticalAlerts, Encounters, LabOrders, PharmacyQueue, Stock } from "./pages/clinical";
import { FrontDesk, Messages, MyAppointments, MyBills, MyDetails, MyRecords, Patients, WaitingList } from "./pages/desk";
import { Audit, Beds, Billing, Overview, Platform } from "./pages/operations";
import { Form, ToastProvider, useAction } from "./ui";
import "./styles.css";

const MENU = {
  patient: [["Assistant", Assistant], ["Appointments", MyAppointments], ["Results and summaries", MyRecords], ["Bills", MyBills], ["Messages", Messages], ["My details", MyDetails]],
  receptionist: [["Front desk", FrontDesk], ["Patients", Patients], ["Waiting list", WaitingList]],
  doctor: [["Consultations", Encounters], ["Critical results", CriticalAlerts], ["Approvals", Approvals], ["Messages", Messages]],
  nurse: [["Patients in clinic", Encounters], ["Approvals", Approvals], ["Beds and admissions", Beds]],
  lab_technician: [["Lab orders", LabOrders]],
  pharmacist: [["Prescriptions", PharmacyQueue], ["Stock", Stock], ["Messages", Messages]],
  billing_officer: [["Invoices", Billing], ["Approvals", Approvals]],
  administrator: [["Overview", Overview], ["Beds and admissions", Beds], ["Stock", Stock], ["Messages", Messages], ["Platform", Platform], ["Audit trail", Audit]],
  sre: [["Platform", Platform], ["Messages", Messages]],
};

function Login({ done }) {
  const act = useAction();
  return (
    <div className="login">
      <div className="card">
        <h1>CityCare</h1>
        <p className="hint">Sign in to the hospital platform.</p>
        <Form submit="Sign in" reset={false} fields={[
          { name: "username", label: "Username", autoComplete: "username", wide: true },
          { name: "password", label: "Password", type: "password", autoComplete: "current-password", wide: true }]}
          onSubmit={(v) => act(() => signIn(v.username.trim(), v.password)).then((user) => { if (user) done(user); return user; })} />
      </div>
    </div>
  );
}

/** Keeps the menu usable when one page fails. */
class PageBoundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed
      ? <div className="notice bad">This page could not be shown. Choose another page, or reload to try again.</div>
      : this.props.children;
  }
}

function App() {
  const [user, setUser] = useState(getSession());
  const [index, setIndex] = useState(0);
  useEffect(() => setSignOutHandler(() => { setUser(null); setIndex(0); }), []);
  if (!user?.role) return <Login done={setUser} />;
  const menu = MENU[user.role] ?? [];
  const [title, Current] = menu[index] ?? menu[0];
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">CityCare</div>
        <nav aria-label="Main">
          {menu.map(([label], i) => (
            <button type="button" key={label} aria-current={i === index ? "page" : undefined} onClick={() => setIndex(i)}>{label}</button>))}
        </nav>
        <div className="who">
          <div>{user.name}<p className="hint">{words(user.role)}</p></div>
          <button type="button" className="button" onClick={signOut}>Sign out</button>
        </div>
      </aside>
      <main key={title}><PageBoundary><Current /></PageBoundary></main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<ToastProvider><App /></ToastProvider>);
