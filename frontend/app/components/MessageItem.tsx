import { Avatar, AvatarFallback } from "~/components/ui/avatar";
import { formatRelativeTime, initials } from "~/lib/format";
import type { Message } from "~/lib/types";

export function MessageItem({ message }: { message: Message }) {
  return (
    <div className="flex gap-3 px-6 py-3">
      <Avatar className="size-8">
        <AvatarFallback className="text-[11px]">
          {initials(message.user_name)}
        </AvatarFallback>
      </Avatar>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">
            {message.user_name ?? "unknown"}
          </span>
          {message.channel_name && (
            <>
              <span>·</span>
              <span>#{message.channel_name}</span>
            </>
          )}
          <span>·</span>
          <span>{formatRelativeTime(message.created_at)}</span>
        </div>
        <p className="mt-1 text-sm whitespace-pre-wrap break-words">
          {message.text}
        </p>
      </div>
    </div>
  );
}
