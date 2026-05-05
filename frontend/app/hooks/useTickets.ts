import { useEffect, useRef, useState } from "react";
import { API_BASE_URL, fetchTickets } from "~/lib/api";
import type { Message, StreamEvent, Ticket } from "~/lib/types";

interface State {
  tickets: Ticket[];
  loading: boolean;
  error: string | null;
  connected: boolean;
}

function mergeMessage(existing: Message[], incoming: Message): Message[] {
  const dupe = existing.some(
    (m) =>
      m.slack_ts === incoming.slack_ts && m.slack_channel === incoming.slack_channel
  );
  if (dupe) return existing;
  return [...existing, incoming].sort((a, b) =>
    a.created_at.localeCompare(b.created_at)
  );
}

function upsert(tickets: Ticket[], evt: StreamEvent): Ticket[] {
  const idx = tickets.findIndex((t) => t.group_key === evt.ticket.group_key);
  let next: Ticket;
  if (idx === -1) {
    next = {
      ...evt.ticket,
      messages: evt.message ? [evt.message] : (evt.ticket.messages ?? []),
    };
    return [next, ...tickets].sort((a, b) =>
      b.updated_at.localeCompare(a.updated_at)
    );
  }
  next = {
    ...evt.ticket,
    messages: evt.message
      ? mergeMessage(tickets[idx].messages, evt.message)
      : [...(evt.ticket.messages ?? tickets[idx].messages)].sort((a, b) =>
          a.created_at.localeCompare(b.created_at)
        ),
  };
  const copy = tickets.slice();
  copy[idx] = next;
  return copy.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

export function useTickets(): State {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const data = await fetchTickets();
        if (cancelled) return;
        setTickets(
          data
            .map((t) => ({
              ...t,
              messages: [...t.messages].sort((a, b) =>
                a.created_at.localeCompare(b.created_at)
              ),
            }))
            .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        );
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();

    const es = new EventSource(`${API_BASE_URL}/stream`);
    sourceRef.current = es;
    es.onopen = () => {
      setConnected(true);
      load();
    };
    es.onmessage = (e) => {
      try {
        const evt = JSON.parse(e.data) as StreamEvent;
        setTickets((prev) => upsert(prev, evt));
      } catch (err) {
        console.error("bad SSE payload", err);
      }
    };
    es.onerror = () => {
      setConnected(false);
    };

    return () => {
      cancelled = true;
      es.close();
    };
  }, []);

  return { tickets, loading, error, connected };
}
