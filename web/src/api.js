import { useCallback, useEffect, useState } from "react";

const KEY = "citycare.session";
let session = JSON.parse(sessionStorage.getItem(KEY) || "null");
let onSignOut = () => {};

export const getSession = () => session;
export const setSignOutHandler = (fn) => (onSignOut = fn);

function save(next) {
  session = next;
  if (next) sessionStorage.setItem(KEY, JSON.stringify(next));
  else sessionStorage.removeItem(KEY);
}

export function signOut() {
  save(null);
  onSignOut();
}

async function send(method, path, body) {
  let response;
  try {
    response = await fetch(`/v1${path}`, {
      method,
      headers: {
        ...(session && { authorization: `Bearer ${session.token}` }),
        ...(body && { "content-type": "application/json" }),
      },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("The hospital system can't be reached. Check your connection and try again.");
  }
  if (response.ok) return response;
  const error = (await response.json().catch(() => null))?.error;
  if (response.status === 401 && session) {
    signOut();
    throw new Error("Your session has ended. Sign in again.");
  }
  const fields = error?.details?.map?.((d) => `${d.field.replace(/^body\./, "")}: ${d.problem}`).join("; ");
  throw new Error(fields || error?.message || "Something went wrong. Try again.");
}

export const get = (path) => send("GET", path).then((r) => r.json());
export const post = (path, body = {}) => send("POST", path, body).then((r) => r.json());
export const put = (path, body) => send("PUT", path, body).then((r) => r.json());

export async function openFile(path) {
  const url = URL.createObjectURL(await (await send("GET", path)).blob());
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export async function signIn(username, password) {
  const { access_token: token } = await post("/auth/login", { username, password });
  save({ token });
  save({ token, ...(await get("/auth/me")) });
  return session;
}

/** Loads data for a page. Pass null to skip, and `every` (ms) to refresh in the background. */
export function useData(path, every) {
  const [state, setState] = useState({ loading: Boolean(path) });
  const load = useCallback(async () => {
    if (!path) return setState({ loading: false });
    try {
      const data = await get(path);
      setState({ data, loading: false });
    } catch (error) {
      setState((old) => ({ ...old, error: error.message, loading: false }));
    }
  }, [path]);
  useEffect(() => {
    setState({ loading: Boolean(path) });
    load();
    if (!every) return undefined;
    const timer = setInterval(load, every);
    return () => clearInterval(timer);
  }, [load, every, path]);
  return { ...state, items: state.data?.items ?? [], reload: load };
}

/** Names for patient ids on a list, loaded in one request. */
export function useNames(rows) {
  const ids = [...new Set(rows.map((r) => r.patient_id))].filter(Boolean).sort().join(",");
  const { items } = useData(ids ? `/patients?size=100&ids=${ids}` : null);
  return Object.fromEntries(items.map((p) => [p.id, p.name]));
}

const zone = { timeZone: "Asia/Kolkata" };
export const dateTime = (v) =>
  v ? new Date(v).toLocaleString("en-IN", { ...zone, day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "–";
export const time = (v) => new Date(v).toLocaleTimeString("en-IN", { ...zone, hour: "numeric", minute: "2-digit" });
export const day = (offset = 0) => new Date(Date.now() + offset * 864e5).toLocaleDateString("en-CA", zone);
export const money = (v) => `₹${Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`;
export const words = (v) => {
  const text = String(v ?? "").replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};
