import type { Metadata } from "next";
import "./globals.css";
import { CrmShell } from "@/frontend/components/shell/CrmShell";
import { RbacProvider } from "@/frontend/providers/RbacProvider";

export const metadata: Metadata = {
  title: "CommerceCRM — Krayin × Zoho × Copilot RAG",
  description:
    "Unified E-Commerce & B2B CRM with RBAC Role Gateway (Intern, Analyst, Manager), Krayin Kanban Pipelines, and PEP-enforced AI Copilot RAG.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="h-full bg-[#f7f8fa] text-slate-900">
        <RbacProvider>
          <CrmShell>{children}</CrmShell>
        </RbacProvider>
      </body>
    </html>
  );
}
