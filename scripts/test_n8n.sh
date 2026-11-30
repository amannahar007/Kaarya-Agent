#!/usr/bin/env bash
# Quick smoke test. Full suite: scripts/test_n8n.py
: "${N8N_WEBHOOK_URL:?set N8N_WEBHOOK_URL}"; : "${N8N_SECRET:?set N8N_SECRET}"
post() { curl -s -o /dev/stderr -w "HTTP %{http_code}\n" -X POST "$N8N_WEBHOOK_URL" \
  -H "Content-Type: application/json" -H "X-API-Key: ${3:-$N8N_SECRET}" -d "$2"; echo " ^ $1"; echo; }
post "bad key (expect 401/403)" '{"tool":"check_stock","args":{"item":"sugar"}}' wrong
post "read stock (expect 200 ok)" '{"tool":"check_stock","args":{"item":"cheeni"}}'
post "balance (expect 200 ok)" '{"tool":"get_customer_balance","args":{"customer":"Sharma ji"}}'
post "write w/o confirm (expect 409)" '{"tool":"add_credit_entry","idempotency_key":"k1","args":{"customer":"Sharma ji","amount":10,"entry_type":"credit_given"}}'
post "bad args (expect 400)" '{"tool":"add_credit_entry","idempotency_key":"k2","confirmed":true,"args":{"customer":"Sharma ji","amount":-1,"entry_type":"credit_given"}}'
