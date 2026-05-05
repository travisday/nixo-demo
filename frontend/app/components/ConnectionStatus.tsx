import { cn } from "~/lib/utils";

export function ConnectionStatus({ connected }: { connected: boolean }) {
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <span
        className={cn(
          "size-2 rounded-full",
          connected
            ? "bg-emerald-500 shadow-[0_0_0_3px_rgba(16,185,129,0.18)]"
            : "bg-rose-500 shadow-[0_0_0_3px_rgba(244,63,94,0.18)]"
        )}
        aria-hidden
      />
      {connected ? "Connected" : "Disconnected"}
    </div>
  );
}
