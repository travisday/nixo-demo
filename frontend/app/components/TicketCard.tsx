import { CategoryBadge } from "./CategoryBadge";
import { formatRelativeTime } from "~/lib/format";
import type { Ticket } from "~/lib/types";
import { cn } from "~/lib/utils";

interface Props {
  ticket: Ticket;
  selected: boolean;
  isNew: boolean;
  onSelect: () => void;
}

export function TicketCard({ ticket, selected, isNew, onSelect }: Props) {
  const last = ticket.messages[ticket.messages.length - 1];
  const channels = Array.from(
    new Set(ticket.messages.map((m) => m?.channel_name).filter(Boolean))
  );
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        "w-full text-left px-4 py-3 border-l-2 transition-colors",
        "hover:bg-muted/60 focus-visible:outline-none focus-visible:bg-muted/60",
        selected
          ? "border-l-primary bg-muted"
          : "border-l-transparent bg-transparent"
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <CategoryBadge category={ticket.category} />
          {isNew && !selected && (
            <span className="size-1.5 rounded-full bg-blue-500 animate-pulse shrink-0" />
          )}
        </div>
        <span className="text-[11px] text-muted-foreground whitespace-nowrap pt-0.5">
          {formatRelativeTime(ticket.updated_at)}
        </span>
      </div>
      <div className="mt-2 text-sm font-medium line-clamp-2">
        {ticket.title}
      </div>
      <div className="mt-1 flex items-center gap-2 text-[11px] text-muted-foreground">
        <span className="truncate">
          {channels.length > 0 ? channels.map((c) => `#${c}`).join(", ") : "—"}
        </span>
        <span>·</span>
        <span className="whitespace-nowrap">
          {ticket.messages.length} msg{ticket.messages.length === 1 ? "" : "s"}
        </span>
      </div>
      {last && (
        <div className="mt-1 text-xs text-muted-foreground line-clamp-1">
          {last.user_name ? `${last.user_name}: ` : ""}
          {last.text}
        </div>
      )}
    </button>
  );
}
