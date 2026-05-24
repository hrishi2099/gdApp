import type { Metadata } from "next";

import "./globals.css";
import { AuthProvider } from "@/lib/auth";

export const metadata: Metadata = {
  title: "gdApp — Ground Disturbance Monitoring",
  description: "Satellite-based monitoring of land plots for new ground disturbance.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
