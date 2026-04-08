"use client";

import { useCallback, useState } from "react";
import { notFound, useParams } from "next/navigation";
import { FiltersBar } from "@/components/filters-bar";
import { InvoicesTable } from "@/components/invoices-table";
import { StatsCards } from "@/components/stats-cards";
import { DepartmentBadge } from "@/components/department-badge";
import { DEPARTMENT_SLUGS } from "@/lib/types";
import type { Invoice } from "@/lib/types";

const VALID_SLUGS = Object.keys(DEPARTMENT_SLUGS);

export default function DepartmentPage() {
  const params = useParams<{ slug: string }>();
  const slug = params.slug;

  if (!VALID_SLUGS.includes(slug)) {
    notFound();
  }

  const department = DEPARTMENT_SLUGS[slug];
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
        params.set("department", department);
        if (filters.search) params.set("search", filters.search);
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
    [department]
  );

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">{department}</h1>
        <DepartmentBadge department={department} />
      </div>

      <StatsCards invoices={invoices} />
      <FiltersBar
        onFiltersChange={fetchInvoices}
        initialDepartment={department}
      />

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
