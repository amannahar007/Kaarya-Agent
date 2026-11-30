import Link from "next/link";
import { ArrowLeft, FileText } from "lucide-react";

export const metadata = {
  title: "Terms & Conditions | Dukaan Voice",
};

export default function TermsPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      <Link
        href="/"
        className="inline-flex items-center gap-2 rounded-md border border-[#272B33] bg-[#17191D] px-3 py-1.5 text-sm text-[#9CA3AF] hover:border-[#3A404B] hover:text-[#F2F4F7]"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Dukaan Voice
      </Link>

      <header className="mt-6 border-b border-[#272B33] pb-5">
        <div className="flex items-center gap-2 text-amber-500">
          <FileText className="h-5 w-5" />
          <span className="text-xs font-medium uppercase tracking-wider">Terms & Conditions</span>
        </div>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-[#F2F4F7]">
          Terms of Use
        </h1>
        <p className="mt-1 text-sm text-[#9CA3AF]">Last updated: November 29, 2026</p>
      </header>

      <section className="mt-6 space-y-6 text-sm leading-6 text-[#D1D5DB]">
        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">1. Experimental Prototype</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            Dukaan Voice is a prototype software tool designed to assist kirana and small-shop owners
            with spoken inventory checks, credit notes, and supplier reorder drafts. It is not a
            certified accounting, GST billing, or regulated financial product.
          </p>
        </div>

        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">2. Human Verification Duty</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            Every write action (`add_credit_entry` and `create_reorder`) requires explicit verbal or
            on-screen confirmation before execution. Shop owners remain responsible for verifying
            customer names, amounts, and supplier reorder quantities in their underlying Google
            Sheet before settling accounts or dispatching supplier orders.
          </p>
        </div>

        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">3. Session & Rate Limits</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            To maintain reliability under high traffic, active voice sessions enforce maximum
            session durations and per-session request rate limits. Automated scraping, credential
            sharing, or abusive traffic against public endpoints is prohibited.
          </p>
        </div>
      </section>
    </main>
  );
}
