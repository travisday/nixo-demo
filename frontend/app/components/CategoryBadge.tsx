import { Badge } from "~/components/ui/badge";
import type { Category } from "~/lib/types";

const META: Record<
  Category,
  { label: string; variant: "default" | "secondary" | "destructive" | "outline"; className?: string }
> = {
  bug: { label: "Bug", variant: "destructive" },
  feature_request: { label: "Feature", variant: "default" },
  support_question: {
    label: "Support",
    variant: "secondary",
    className:
      "bg-amber-100 text-amber-900 dark:bg-amber-500/20 dark:text-amber-200",
  },
  general_question: { label: "General", variant: "outline" },
};

export function CategoryBadge({ category }: { category: Category }) {
  const m = META[category];
  return (
    <Badge variant={m.variant} className={m.className}>
      {m.label}
    </Badge>
  );
}
