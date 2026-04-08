import { google } from "googleapis";
import type { Invoice } from "./types";

function getAuth() {
  const credentials = JSON.parse(process.env.GOOGLE_SERVICE_ACCOUNT_JSON!);
  return new google.auth.GoogleAuth({
    credentials,
    scopes: ["https://www.googleapis.com/auth/spreadsheets.readonly"],
  });
}

export async function getInvoices(): Promise<Invoice[]> {
  const auth = getAuth();
  const sheets = google.sheets({ version: "v4", auth });

  const response = await sheets.spreadsheets.values.get({
    spreadsheetId: process.env.SHEETS_SPREADSHEET_ID!,
    range: "A:J",
  });

  const rows = response.data.values;
  if (!rows || rows.length <= 1) return [];

  // Skip header row
  return rows.slice(1).map((row) => ({
    invoiceDate: row[0] ?? "",
    vendorName: row[1] ?? "",
    invoiceNumber: row[2] ?? "",
    amount: parseFloat(row[3]) || 0,
    currency: row[4] ?? "USD",
    department: row[5] ?? "Financiero",
    sourceMailbox: row[6] ?? "",
    driveLink: row[7] ?? "",
    processedAt: row[8] ?? "",
    messageId: row[9] ?? "",
  })) as Invoice[];
}
