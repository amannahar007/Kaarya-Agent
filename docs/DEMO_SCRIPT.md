# Dukaan Voice — 90-Second Live Demo Script

**Target Duration:** 90 to 120 seconds (one continuous voice session)

## Pre-Demo Verification
1. Confirm backend `/health` shows `gemini_configured: true` and `n8n_configured: true`.
2. Open the app (`http://localhost:3000` or your custom domain) and verify **Low Stock Watch** shows `Sugar (12 kg / min 20 kg)`, `Toor Dal (8 kg / min 15 kg)`, `Tea Powder (5 kg / min 6 kg)`.
3. Click **Start Voice** and wait for `Listening` (`WS CONNECTED`).

## Continuous User Journey

1. **Stock Check (Read + Low-Stock Alert)**
   - **Owner says:** `"Bhaiya, cheeni kitni bachi hai?"`
   - **Expected:** Orb transitions `Tool Running` -> `Speaking`. Agent replies in Hinglish (`"Ek second, check kar raha hoon. Sugar 12 kg bachi hai, low stock hai."`) and `check_stock` appears in **Recent Actions (AuditLog)**.

2. **Barge-In Interruption + Customer Balance (Read)**
   - **Owner interrupts mid-speech:** `"Rehne do, Sharma ji ka hisaab batao."`
   - **Expected:** Orb flashes `Interrupted`, audio playback stops immediately (0ms queue flush), `Interruptions` metric increments, and agent calls `get_customer_balance("Sharma ji")` and speaks `"Sharma ji par Rs 500 udhaar hai."`

3. **Udhaar Entry with Confirmation Gate (Write)**
   - **Owner says:** `"Unke naam 450 rupaye udhaar likh do, atta aur chini."`
   - **Expected:** Server blocks immediate execution (`confirmation_required`), **Confirm Ledger Entry** card opens showing `Sharma ji | Rs 450.00 | credit_given | atta aur chini`, and agent asks `"Sharma ji ke naam 450 rupaye udhaar, atta aur chini ke liye, theek hai?"`
   - **Owner confirms:** `"Haan, theek hai."`
   - **Expected:** Write executes with deterministic `idempotency_key`, new row appears in Google Sheet `Ledger` tab + `Recent Actions (AuditLog)` (`add_credit_entry ok`), and agent confirms `"Sharma ji ka hisaab likh diya hai."`

4. **Supplier Reorder with Confirmation Gate (Write)**
   - **Owner says:** `"Aur Sugar 50 kilo mangwa do."`
   - **Expected:** Confirmation card opens for `Reorder 50 x Sugar`, agent reads back `"50 kilo Sugar ka reorder, theek hai?"`
   - **Owner confirms:** `"Haan kar do."`
   - **Expected:** Row saved to Google Sheet `Reorders` tab (`pending_owner_send`) and `Recent Actions (AuditLog)` shows `create_reorder ok`.

5. **AuditLog & Replay Safety Verification**
   - Show the **AuditLog** tab in Google Sheets and **Recent Actions** panel in the UI.
   - Show `scripts/test_n8n.py` output confirming replaying the same `idempotency_key` returns `duplicate: true` without adding a second row.
