import { Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ScrollArea } from "~/components/ui/scroll-area";
import { Separator } from "~/components/ui/separator";
import type { Ticket } from "~/lib/types";
import { TicketCard } from "./TicketCard";

interface Props {
  tickets: Ticket[];
  loading: boolean;
  selectedGroupKey: string | null;
  onSelect: (groupKey: string) => void;
}

export function TicketList({ tickets, loading, selectedGroupKey, onSelect }: Props) {
  // Snapshot of group_key → message count taken once loading finishes.
  // Anything beyond this baseline is "new".
  const baseline = useRef<Map<string, number> | null>(null);
  const [newKeys, setNewKeys] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (loading) return;
    if (baseline.current === null) {
      // First settled load — record baseline, nothing is "new" yet.
      baseline.current = new Map(tickets.map((t) => [t.group_key, t.messages.length]));
      return;
    }
    const base = baseline.current;
    const next = new Set<string>();
    for (const t of tickets) {
      const prev = base.get(t.group_key);
      if (prev === undefined || t.messages.length > prev) {
        next.add(t.group_key);
      }
    }
    setNewKeys(next);
    // Keep baseline current so subsequent updates are diffed correctly.
    for (const t of tickets) {
      base.set(t.group_key, t.messages.length);
    }
  }, [tickets, loading]);

  // Clear "new" badge when the user selects a ticket.
  const handleSelect = (groupKey: string) => {
    setNewKeys((prev) => {
      if (!prev.has(groupKey)) return prev;
      const next = new Set(prev);
      next.delete(groupKey);
      return next;
    });
    onSelect(groupKey);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-baseline justify-between px-4 py-3">
        <h2 className="text-sm font-semibold tracking-tight">Tickets</h2>
        <span className="text-xs text-muted-foreground">{tickets.length}</span>
      </div>
      <Separator />
      <ScrollArea className="flex-1">
        {loading && tickets.length === 0 ? (
          <div className="flex h-40 items-center justify-center text-xs text-muted-foreground">
            <Loader2 className="mr-2 size-3 animate-spin" />
            Loading…
          </div>
        ) : tickets.length === 0 ? (
          <div className="flex h-40 flex-col items-center justify-center gap-2 px-6 text-center text-xs text-muted-foreground">
            <Loader2 className="size-3 animate-spin" />
            Waiting for messages…
          </div>
        ) : (
          <ul className="divide-y divide-border/60">
            {tickets.map((t) => (
              <li key={t.group_key}>
                <TicketCard
                  ticket={t}
                  selected={t.group_key === selectedGroupKey}
                  isNew={newKeys.has(t.group_key)}
                  onSelect={() => handleSelect(t.group_key)}
                />
              </li>
            ))}
          </ul>
        )}
      </ScrollArea>
    </div>
  );
}
