import { Inbox } from "lucide-react";
import { useEffect, useRef } from "react";
import { ScrollArea } from "~/components/ui/scroll-area";
import { Separator } from "~/components/ui/separator";
import type { Ticket } from "~/lib/types";
import { CategoryBadge } from "./CategoryBadge";
import { MessageItem } from "./MessageItem";

export function MessageThread({ ticket }: { ticket: Ticket | null }) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const prevGroupKey = useRef<string | null>(null);

  useEffect(() => {
    if (!ticket) return;
    const isNewTicket = prevGroupKey.current !== ticket.group_key;
    prevGroupKey.current = ticket.group_key;
    bottomRef.current?.scrollIntoView({
      behavior: isNewTicket ? "instant" : "smooth",
    });
  }, [ticket?.group_key, ticket?.messages.length]);

  if (!ticket) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-muted-foreground">
        <Inbox className="size-8 opacity-50" />
        <p className="text-sm">Select a ticket to see the thread</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <div className="px-6 py-4">
        <div className="flex items-center gap-2">
          <CategoryBadge category={ticket.category} />
          <span className="font-mono text-[11px] text-muted-foreground">
            {ticket.group_key}
          </span>
        </div>
        <h1 className="mt-2 text-lg font-semibold tracking-tight">
          {ticket.title}
        </h1>
      </div>
      <Separator />
      <ScrollArea className="flex-1">
        <div className="divide-y divide-border/60">
          {ticket.messages.map((m) => (
            <MessageItem key={m.id} message={m} />
          ))}
          <div ref={bottomRef} />
        </div>
      </ScrollArea>
    </div>
  );
}
