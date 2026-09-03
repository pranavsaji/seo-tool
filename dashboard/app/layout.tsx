import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SEO Intelligence | AI-Powered SEO Dashboard",
  description: "World-class SEO made accessible. Understand your site, beat your competitors, and grow your traffic — no marketing degree required.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
