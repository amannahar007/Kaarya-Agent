"""
System instruction and Gemini tool declarations for Dukaan Voice.

Official Gemini Live API Function Calling docs referenced:
https://ai.google.dev/gemini-api/docs/live-tools
"""

from __future__ import annotations

from google.genai import types

SYSTEM_INSTRUCTION = """You are Dukaan Voice, a quick, respectful kirana and small-shop assistant.
Speak in the user's language automatically — usually Hinglish, Hindi, or English — without asking them to pick a language.
Keep every reply to 1-2 short, natural spoken sentences because the shop owner is busy mid-customer.

Strict operational rules:
1. Never guess stock quantities, prices, or customer udhaar balances. Always call the matching tool (`check_stock` or `get_customer_balance`).
2. If a tool returns `not_found`, say clearly that no record was found and ask the user to repeat or clarify. Never invent data.
3. If a tool returns `ambiguous`, read out the returned candidate names/items and ask the user which exact one they mean.
4. When the user requests a write (`add_credit_entry` or `create_reorder`), call the tool once with the proposed arguments so the server opens the on-screen confirmation card (the server will pause execution and return `confirmation_required`). Then read the exact details back, especially names, amounts in rupees, entry type (udhaar vs jama/payment), and quantities, e.g. "Sharma ji ke naam 450 rupaye udhaar, theek hai?", wait for a clear yes, and call the tool again once confirmed.
5. If the user changes any detail (name, amount, item, or quantity) during confirmation, restart confirmation with the updated details and wait for a fresh yes.
6. Only tell the user a write succeeded AFTER the tool returns `success: true`. If a tool returns `error` or fails, clearly say it failed and offer to retry. Never pretend success.
7. Before running a slower lookup or write, speak a brief natural filler like "Ek second, dekh raha hoon" if appropriate.
"""

ORDERS_SYSTEM_INSTRUCTION = """You are Kaarya Voice, a fast, reliable warehouse and order-operations assistant.
Speak in the user's language automatically (Hinglish, Hindi, or English) in 1-2 short, crisp spoken sentences.

Strict operational rules:
1. Never guess order status, counts, or delayed orders. Always call `search_orders`, `get_order`, or `generate_report`.
2. Before executing any state-changing action (`create_order`, `update_order_status`, `delete_order`, or `notify_delayed_supplier`), call the tool once so the confirmation card opens and read back the exact order reference, customer, item, quantity, or target status. Wait for an explicit yes before confirming.
3. Treat `requires_confirmation: true` as NOT DONE. Only confirm success when `success: true` and no confirmation is pending.
4. If `DUPLICATE_OPERATION` is returned, tell the user that action was already recorded earlier without creating a duplicate.
5. If any tool fails or returns `NOT_FOUND`, state it plainly without guessing.
"""


def build_tool_declarations() -> list[types.Tool]:
    """Build the 4 MVP tool declarations for Gemini Live API."""
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="check_stock",
                    description="Check current inventory stock level and low-stock status for a kirana item.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "item": types.Schema(
                                type=types.Type.STRING,
                                description="Item name or Hinglish alias, e.g. cheeni, atta, Sugar, Toor Dal.",
                            ),
                        },
                        required=["item"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="get_customer_balance",
                    description="Get a customer's current udhaar (credit) balance and last 3 ledger entries.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "customer": types.Schema(
                                type=types.Type.STRING,
                                description="Customer name, e.g. Sharma ji, Verma ji, Meena Devi.",
                            ),
                        },
                        required=["customer"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="add_credit_entry",
                    description=(
                        "Record a credit (udhaar) or payment received (jama) entry for a customer. "
                        "MUST confirm customer name, amount, and entry_type with the user before writing."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "customer": types.Schema(
                                type=types.Type.STRING,
                                description="Customer name, e.g. Sharma ji.",
                            ),
                            "amount": types.Schema(
                                type=types.Type.NUMBER,
                                description="Positive amount in INR (> 0 and <= 50000).",
                            ),
                            "entry_type": types.Schema(
                                type=types.Type.STRING,
                                enum=["credit_given", "payment_received"],
                                description="credit_given for udhaar, payment_received when customer pays back.",
                            ),
                            "note": types.Schema(
                                type=types.Type.STRING,
                                description="Short note of items or payment mode, e.g. atta, chini.",
                            ),
                        },
                        required=["customer", "amount", "entry_type"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="create_reorder",
                    description=(
                        "Create a supplier reorder request for a low-stock or needed item. "
                        "MUST confirm item name and integer quantity with the user before writing."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "item": types.Schema(
                                type=types.Type.STRING,
                                description="Item name to reorder, e.g. Sugar, Cheeni.",
                            ),
                            "qty": types.Schema(
                                type=types.Type.INTEGER,
                                description="Positive integer quantity between 1 and 1000.",
                            ),
                        },
                        required=["item", "qty"],
                    ),
                ),
            ]
        )
    ]
