"use client";

import { useCallback, useEffect, useState } from "react";
import { StatsCards } from "@/components/stats-cards";
import { FiltersBar } from "@/components/filters-bar";
import { InvoicesTable } from "@/components/invoices-table";
import type { Invoice } from "@/lib/types";

export default function DashboardPage() {
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchInvoices = useCallback(
    async (filters: {
      search: string;
      department: string;
      dateFrom: string;
      dateTo: string;
    }) => {
      setLoading(true);
      try {
        const params = new URLSearchParams();
        if (filters.search) params.set("search", filters.search);
        if (filters.department) params.set("department", filters.department);
        if (filters.dateFrom) params.set("dateFrom", filters.dateFrom);
        if (filters.dateTo) params.set("dateTo", filters.dateTo);

        const res = await fetch(`/api/invoices?${params.toString()}`);
        if (!res.ok) throw new Error("Failed to fetch");
        const data: Invoice[] = await res.json();
        setInvoices(data);
      } catch (error) {
        console.error("Error fetching invoices:", error);
        setInvoices([]);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Dashboard</h1>
        <p className="text-zinc-500">
          Resumen de facturas procesadas automáticamente
        </p>
      </div>

      <StatsCards invoices={invoices} />
      <FiltersBar onFiltersChange={fetchInvoices} />

      {loading ? (
        <div className="flex items-center justify-center py-12">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-zinc-200 border-t-zinc-800" />
        </div>
      ) : (
        <InvoicesTable data={invoices} />
      )}
    </div>
  );
}
