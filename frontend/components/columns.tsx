"use client";

import { type ColumnDef } from "@tanstack/react-table";
import { ArrowUpDown, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DepartmentBadge } from "@/components/department-badge";
import { formatCurrency, formatDate } from "@/lib/utils";
import type { Invoice } from "@/lib/types";

export const columns: ColumnDef<Invoice>[] = [
  {
    accessorKey: "invoiceDate",
    header: ({ column }) => (
      <Button
        variant="ghost"
        onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        className="-ml-4"
      >
        Fecha
        <ArrowUpDown className="ml-2 h-4 w-4" />
      </Button>
    ),
    cell: ({ row }) => formatDate(row.getValue("invoiceDate")),
  },
  {
    accessorKey: "vendorName",
    header: ({ column }) => (
      <Button
        variant="ghost"
        onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        className="-ml-4"
      >
        Proveedor
        <ArrowUpDown className="ml-2 h-4 w-4" />
      </Button>
    ),
  },
  {
    accessorKey: "invoiceNumber",
    header: "N° Factura",
  },
  {
    accessorKey: "amount",
    header: ({ column }) => (
      <Button
        variant="ghost"
        onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        className="-ml-4"
      >
        Monto
        <ArrowUpDown className="ml-2 h-4 w-4" />
      </Button>
    ),
    cell: ({ row }) =>
      formatCurrency(row.getValue("amount"), row.original.currency),
  },
  {
    accessorKey: "department",
    header: "Departamento",
    cell: ({ row }) => (
      <DepartmentBadge department={row.getValue("department")} />
    ),
  },
  {
    accessorKey: "sourceMailbox",
    header: "Buzón",
    cell: ({ row }) => (
      <span className="text-zinc-500">{row.getValue("sourceMailbox")}</span>
    ),
  },
  {
    id: "pdf",
    header: "PDF",
    cell: ({ row }) => {
      const link = row.original.driveLink;
      if (!link) return null;
      return (
        <a
          href={link}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-sm text-blue-600 hover:text-blue-800"
        >
          Ver
          <ExternalLink className="h-3 w-3" />
        </a>
      );
    },
  },
];
