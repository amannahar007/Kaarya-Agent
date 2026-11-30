import type { Metadata } from "next";
import "./globals.css";

const appName = process.env.NEXT_PUBLIC_APP_NAME || "Dukaan Voice";
const appDomain = process.env.NEXT_PUBLIC_APP_DOMAIN || "dukaanvoice.in";

export const metadata: Metadata = {
  metadataBase: new URL(`https://${appDomain}`),
  title: `${appName} | Kirana Stock & Udhaar Voice Agent`,
  description:
    "Hands-free Hinglish voice assistant for kirana inventory lookups, customer udhaar ledger entries, and supplier reorders.",
  icons: {
    icon: "/icon.svg",
  },
  alternates: {
    canonical: "/",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#111215] text-[#F2F4F7] antialiased selection:bg-[#D97706]/30 selection:text-[#F2F4F7]">
        {children}
      </body>
    </html>
  );
}
