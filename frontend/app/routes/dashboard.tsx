import { useMemo, useState } from "react";
import { ConnectionStatus } from "~/components/ConnectionStatus";
import { MessageThread } from "~/components/MessageThread";
import { TicketList } from "~/components/TicketList";
import { useTickets } from "~/hooks/useTickets";

export function meta() {
  return [{ title: "FDE Inbox" }];
}

export default function Dashboard() {
  const { tickets, loading, connected } = useTickets();
  const [selected, setSelected] = useState<string | null>(null);

  const selectedTicket = useMemo(
    () => tickets.find((t) => t.group_key === selected) ?? null,
    [tickets, selected]
  );

  return (
    <div className="flex h-screen flex-col bg-background text-foreground">
      <header className="flex items-center justify-between border-b px-6 py-3">
        <div className="flex items-baseline gap-3">
          <h1 className="text-sm font-semibold tracking-tight">FDE Inbox</h1>
          <span className="text-[11px] text-muted-foreground">
            Real-time customer signal
          </span>
        </div>
        <div className="flex items-center gap-4">
          <ConnectionStatus connected={connected} />
        </div>
      </header>
      <main className="grid min-h-0 flex-1 grid-cols-[340px_1fr]">
        <aside className="min-h-0 border-r">
          <TicketList
            tickets={tickets}
            loading={loading}
            selectedGroupKey={selected}
            onSelect={setSelected}
          />
        </aside>
        <section className="min-h-0">
          <MessageThread ticket={selectedTicket} />
        </section>
      </main>
    </div>
  );
}
