import type { Metadata } from "next";
import { Inter, Plus_Jakarta_Sans } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import { AuthProvider } from "@/components/auth/auth-context";
import { WorkflowProvider } from "@/components/workflow/workflow-context";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["600", "700", "800"],
  variable: "--font-display",
  display: "swap",
});

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-sans",
  display: "swap",
});

export const metadata: Metadata = {
  title: "SpendWise-AI | Invest in creators with intelligence",
  description: "Discover trends, assess creators, audit campaign performance and optimize budgets with SpendWise-AI.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${plusJakarta.variable} ${inter.variable}`}>
      <body>
        <AuthProvider>
          <WorkflowProvider>
            <AppShell>{children}</AppShell>
          </WorkflowProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
