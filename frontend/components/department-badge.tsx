import { Badge } from "@/components/ui/badge";
import { getDepartmentColor } from "@/lib/utils";
import type { Department } from "@/lib/types";

export function DepartmentBadge({ department }: { department: Department }) {
  return (
    <Badge variant="secondary" className={getDepartmentColor(department)}>
      {department}
    </Badge>
  );
}
