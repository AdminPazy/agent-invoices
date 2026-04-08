"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { DepartmentBadge } from "@/components/department-badge";
import { formatCurrency, formatDate } from "@/lib/utils";
import { DEPARTMENTS, type Invoice } from "@/lib/types";

interface StatsCardsProps {
  invoices: Invoice[];
}

export function StatsCards({ invoices }: StatsCardsProps) {
  const totalAmount = invoices.reduce((sum, inv) => sum + inv.amount, 0);
  const mainCurrency =
    invoices.length > 0 ? invoices[0].currency : "USD";

  const byDepartment = DEPARTMENTS.map((dept) => {
    const deptInvoices = invoices.filter((inv) => inv.department === dept);
    return {
      department: dept,
      count: deptInvoices.length,
      total: deptInvoices.reduce((sum, inv) => sum + inv.amount, 0),
    };
  });

  const lastProcessed =
    invoices.length > 0
      ? invoices.reduce((latest, inv) =>
          inv.processedAt > latest.processedAt ? inv : latest
        ).processedAt
      : null;

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-zinc-500">
            Total Facturas
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-2xl font-bold">{invoices.length}</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-zinc-500">
            Monto Total
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-2xl font-bold">
            {formatCurrency(totalAmount, mainCurrency)}
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-zinc-500">
            Por Departamento
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-2">
            {byDepartment.map(
              (d) =>
                d.count > 0 && (
                  <div key={d.department} className="flex items-center gap-1.5">
                    <DepartmentBadge department={d.department} />
                    <span className="text-sm text-zinc-600">{d.count}</span>
                  </div>
                )
            )}
            {invoices.length === 0 && (
              <span className="text-sm text-zinc-400">Sin datos</span>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-zinc-500">
            Último Procesamiento
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-2xl font-bold">
            {lastProcessed ? formatDate(lastProcessed) : "—"}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
