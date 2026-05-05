import type { Ticket } from "./types";

export const API_BASE_URL =
  (import.meta.env.VITE_API_URL as string | undefined) ??
  "http://localhost:8000";

export async function fetchTickets(): Promise<Ticket[]> {
  const res = await fetch(`${API_BASE_URL}/tickets`);
  if (!res.ok) throw new Error(`/tickets ${res.status}`);
  return res.json();
}
