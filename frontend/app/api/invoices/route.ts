import { NextRequest, NextResponse } from "next/server";
import { getInvoices } from "@/lib/sheets";
import type { Invoice } from "@/lib/types";

export async function GET(request: NextRequest) {
  try {
    const { searchParams } = request.nextUrl;
    const department = searchParams.get("department");
    const search = searchParams.get("search");
    const dateFrom = searchParams.get("dateFrom");
    const dateTo = searchParams.get("dateTo");

    let invoices: Invoice[] = await getInvoices();

    if (department) {
      invoices = invoices.filter(
        (inv) => inv.department.toLowerCase() === department.toLowerCase()
      );
    }

    if (search) {
      const q = search.toLowerCase();
      invoices = invoices.filter(
        (inv) =>
          inv.vendorName.toLowerCase().includes(q) ||
          inv.invoiceNumber.toLowerCase().includes(q) ||
          inv.sourceMailbox.toLowerCase().includes(q)
      );
    }

    if (dateFrom) {
      invoices = invoices.filter((inv) => inv.invoiceDate >= dateFrom);
    }

    if (dateTo) {
      invoices = invoices.filter((inv) => inv.invoiceDate <= dateTo);
    }

    return NextResponse.json(invoices, {
      headers: {
        "Cache-Control": "s-maxage=60, stale-while-revalidate=30",
      },
    });
  } catch (error) {
    console.error("Failed to fetch invoices:", error);
    return NextResponse.json(
      { error: "Failed to fetch invoices" },
      { status: 500 }
    );
  }
}
