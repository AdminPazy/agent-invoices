export const DEPARTMENTS = ["Marketing", "Operaciones", "Tecnología", "Financiero", "B2B", "Ventas"] as const;
export type Department = (typeof DEPARTMENTS)[number];

export const DEPARTMENT_SLUGS: Record<string, Department> = {
  marketing: "Marketing",
  operaciones: "Operaciones",
  tecnologia: "Tecnología",
  financiero: "Financiero",
  b2b: "B2B",
  ventas: "Ventas",
};

export interface Invoice {
  invoiceDate: string;
  vendorName: string;
  invoiceNumber: string;
  amount: number;
  currency: string;
  department: Department;
  sourceMailbox: string;
  driveLink: string;
  processedAt: string;
  messageId: string;
}
