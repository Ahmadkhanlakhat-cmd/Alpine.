# Phase 3J.1 — Ordering Failure Root-Cause Investigation

**Date:** 2026-11-19  
**Scope:** Read-only investigation. No application code, database records, configuration, or customer data was modified during this audit.  
**Primary evidence:** `backend/tests/phase3j_stress_results.json`, live read-only API/DB inspection, static code trace, offline re-parsing with production `MENU_CACHE` loaded from the running stack’s database.

---

## 1. Test safety verification

### 1.1 Which database did the runner use?

| Item | Finding |
|------|---------|
| Runner | `backend/scripts/run_phase3j_stress.py` |
| API target | `STRESS_BASE_URL` default `http://127.0.0.1:8000` (live uvicorn process) |
| DB connection | Whatever the **running backend** loads from project `.env` — template shows `DATABASE_URL=postgresql+psycopg://…@localhost:54329/restaurant_ai` (`.env.example`) |
| Isolation | **None.** This is **not** the pytest SQLite path (`scripts/test_backend.bat` sets `DATABASE_URL=sqlite:///./test_restaurant_ai.db`). Phase 3J wrote to the **same PostgreSQL** the restaurant uses locally. |

### 1.2 Was test data isolated from normal restaurant data?

**No.**

- All scenarios used `restaurant_id=1` (**Fifth Avenue Pizza Co**, 100 menu items in live API at time of test).
- **18 `conversations` rows** were created/updated with keys `phase3j-*` (and setup keys below).
- **No separate test tenant** or transaction rollback.

### 1.3 Pending orders created during setup (read-only inspection)

| Order | Customer key | Status | Items (DB snapshot) | Created (UTC) |
|-------|----------------|--------|---------------------|----------------|
| `RA-0EF9ABFD` | `phase3j-9-setup` | `pending` | 1× Chicken Thunder Zinger, PKR 420 | 2026-11-19T13:29:13Z |
| `RA-5E336066` | `phase3j-18-setup` | `pending` | 1× Chicken Thunder Zinger, PKR 420 | 2026-11-19T13:30:49Z |

**How they were created**

- **Scenario 9 prelude:** Messages `1 Thunder Zinger` → … → `Confirm`. Prelude was **incorrect** (poll path wandered: `Large`, `Yes / Haan` → category poll, `Parcel` while still on “more items” flow). A confirm still placed an order.
- **Scenario 18 prelude:** `1 Thunder Zinger` → `No / Nahi` → `Parcel` → `Confirm`. Order placed **before** the scenario-18 “repeat order” message.

**Associated conversations (API read-only, post-test)**

| Conversation ID | Customer key | Messages stored | Cart lines after test |
|-----------------|--------------|-----------------|------------------------|
| 1039 | `phase3j-9-setup` | 2 | 0 (cleared post-order) |
| 1048 | `phase3j-18-setup` | 2 | 0 (cleared post-order) |

Test inputs for those orders are in `phase3j_stress_results.json` → `prelude_transcript` for scenarios 9 and 18.

### 1.4 Impact on real customer data

| Risk | Assessment |
|------|------------|
| Real WhatsApp numbers | **Unlikely affected** — keys are synthetic `phase3j-*`, not phone JIDs. |
| Restaurant #1 operational data | **Affected** — extra conversations, two pending orders, message history noise in production-local DB. |
| Menu/pricing | Unchanged. |
| Other restaurants | Not targeted (`restaurant_id=1` only). |

**Recommendation (ops, not done in this audit):** Mark or cancel test orders `RA-0EF9ABFD` / `RA-5E336066` manually if they should not appear on the kitchen board; document that Phase 3J must use SQLite or a disposable DB.

---

## 2. Critical failures — verified root causes

Severity: **P0** = wrong qty/bill; **P1** = wrong cart/intent; **P2** = clarification/UX.

### Summary table

| Scenario | Symptom | Root cause (verified) | Severity |
|----------|---------|----------------------|----------|
| **#16** | `500× Cold Drink (500ml)` | `phrase_qty()` applies `QTY_RE` to `500ml` **without stripping `NNNml` volumes**; `VOLUME_RE` only removes litre patterns | **P0** |
| **#15** | `4× Karak Chai` instead of 4 burgers; drink not removed | Multi-factor: `normalize_numbers` turns `do`→`2` in `4 kar do`; fuzzy match + agent/rules merge; no cart-edit intent; `is_confirmation` treats substring **`kar do`** as checkout (see §4) | **P0 / P1** |
| **#1** | Reply claims 4 items; cart has 2; fries poll | **`split_order_phrases` splits on `\s+or\s+`** (Roman Urdu “or” = and); agent `reply` returned **before** cart verified; half fries size not applied; `crunchy wrap` ≠ menu name **Crunchy Madness** | **P1** |
| **#11** | Half fries → **Pizza Fries Regular** | Rules offline sim: **no lines**; live result consistent with **LLM `order_phrase` / prefix** choosing wrong item; `half`→`Regular` in `size_from_text` when matched | **P1** |
| **#12** | Abbreviations not added | No synonyms for `zngr`, `crnchy wrap`, `friz`; `ITEM_SYNONYMS` only has `zinger`/`thunder zinger` | **P1** |
| **#17** | Cart modify → order-status “no recent order” | `order_status_inquiry()` **true** because **`"der"` substring-matches inside `"order"`** and `"ni"` in `cancel ni`; runs when **`plan is None`**, **before** `parse_order_request` | **P1** |
| **#18** | Repeat order → pending status text | Same **`der`⊂`order` false positive**; customer has pending order from prelude → `order_status_reply()`; **no reorder pipeline** in codebase | **P1** |
| **#9** (related) | “Kal wala burger” → status | Same `order_status_inquiry` false positive; no “reorder previous items” feature | **P1** |

---

## 3. Per-failure execution paths

Legend: **Divergence** = where expected vs actual behavior splits.

### #16 — `aik burger or adhi fries or 500ml coke`

| Step | What happened |
|------|----------------|
| 1 Incoming | Single line, Roman Urdu + sizes. |
| 2 Intent | `agent_mode=primary` → `run_agent_turn()`; also rules path later. |
| 3 Agent | Likely `order_phrase(s)` + reply; not captured in JSON (no provider text stored). |
| 4 Rules | `split_order_phrases` → `['aik burger', 'adhi fries', '500ml coke']` (also splits **`or`**). |
| 5 Product match | `aik burger` → category/flavor poll; `adhi fries` → unknown/off-menu token; **`500ml coke` → qty **500**, match Cold Drink (item_id 106 live). |
| 6 Poll | Flavor poll for generic “burger”. |
| 7 Cart | **500× Cold Drink (500ml)** merged. |
| 8 DB | `conversations.cart` JSON updated. |
| 9 Reply | Poll text + possible agent prefix. |

**Divergence:** `cart.py` `phrase_qty()` (lines 236–239): `VOLUME_RE.sub` does not remove `\d+ml`; `QTY_RE.match("500ml coke")` → **500**.

**Functions:** `split_order_phrases`, `phrase_qty`, `parse_order_request`, `merge_cart`, `main.chat`.

---

### #15 — `pehle 2 burger thay ab 4 kar do aur drink remove`

| Step | What happened |
|------|----------------|
| Prelude | Cart: 2× Chicken Thunder Zinger (setup message `2 Thunder Zinger`). |
| 1 Incoming | Cart modification + quantity change + remove drink. |
| 2 Intent | **No** `CART_EDIT` classifier; agent may emit spurious lines. |
| 3 Agent | Probable `order_phrase` containing **Karak Chai** or multi-line mis-parse (live cart: ids 39 + **89 Karak Chai ×4**). |
| 4 Rules | Offline parse: `normalize_numbers` → phrase **`4 kar 2`**; unknown tokens; **empty `lines`** from rules alone — implicates agent output path. |
| 5 Match | **Karak Chai** fuzzy match on `kar` tokens; qty **4** from phrase. |
| 6 Poll | Jumped to **fulfillment** (cart had lines + `more_done` / checkout heuristics). |
| 7 Cart | 2× Zinger **unchanged** + **4× Karak Chai** appended (wrong). |
| 8 DB | Persisted inconsistent cart. |

**Divergence:** (a) `NUM_MAP` `\bdo\b` → `2` corrupts **kar do**; (b) no logic for “update quantity” / “remove drink”; (c) `is_confirmation` regex includes **`kar do`** (`main.py` ~1573–1576) — can confuse checkout vs “laga do”.

**Functions:** `normalize_numbers`, `parse_order_request`, `merge_cart`, `is_confirmation` block, agent `order_phrases` injection (`main.py` 1305–1318).

---

### #1 — `Ak thunder zinger burger ak crunchy wrap half plain fries or 1 liter coke`

| Step | What happened |
|------|----------------|
| 1 Incoming | Multi-item Roman Urdu. |
| 2 Intent | Multi-item; `looks_like_multi_item_order` true after splits. |
| 3 Agent | Reply: *“Got it! 1 Chicken Thunder Zinger, 1 Crunchy Wrap, 1 Plain Fries, and 1 Cold Drink (1 Litre) added.”* |
| 4 Rules | Splits: `1 thunder zinger burger`, `1 crunchy wrap`, `half plain fries`, `1 liter coke` — **`or` split not used** in this split because structure uses `ak`/`1` segments (good). Unknown: **crunchy wrap**, **half plain fries** (menu: **Crunchy Madness**, **Plain Fries** needs size). |
| 5 Match | Partial: Zinger + Cold Drink 1L in cart (ids 39, 106 live). |
| 6 Poll | **Size poll** Plain Fries — `pending_poll` set; **wrap never added**. |
| 7 Cart | 2 lines only vs 4 claimed. |
| 8 DB | Cart JSON with `pending_poll.size`. |
| 9 Reply | Agent-style confirmation + size poll (**misleading** vs cart). |

**Divergence:** (1) **`agent_reply_prefix` / plan.reply** surfaced without post-merge validation (`main.py` 1702–1703); (2) missing alias **crunchy wrap → Crunchy Madness**; (3) **half** portion not modeled (only maps to size `Regular` when item already matched).

**Functions:** `run_agent_turn`, `parse_order_request`, `split_order_phrases`, `return_poll`, `save_turn`.

---

### #11 — `fries full nahi half rakhna aur burger double kar do`

| Step | What happened |
|------|----------------|
| 1–3 | Agent/rules mixed. |
| 4 Rules sim | **No catalog lines** — phrases too noisy (`fries full nahi half rakhna`). |
| 5 Live cart | **1× Pizza Fries (Regular)** — wrong product vs “plain fries half”. |
| 6 Poll | **Fulfillment** (checkout stage) despite incomplete order. |

**Divergence:** LLM or weak fuzzy match steered to **Pizza Fries** (id 70); `size_from_text` **`half` → `Regular`** (`cart.py` 654–655). **“double kar do”** not mapped to Double Xtreme / qty 2.

**Functions:** `size_from_text`, `best_catalog_scored`, agent plan, `merge_cart`, fulfillment poll branch.

---

### #12 — `bhai 1 zngr 2 crnchy wrap 3 friz or 1 litr coke`

| Step | What happened |
|------|----------------|
| 4 Rules | Phrases split; **`zngr`, `crnchy wrap`, `friz`** → `unknown`; `1 litr coke` may match drink. |
| 5 Match | Aliases: `zinger`/`thunder zinger` exist; **`zngr` does not**. |
| 6 Poll | Category **Fries & Chicken** (generic “friz”). |
| 7 Cart | **Empty** in JSON. |

**Divergence:** Abbreviation layer missing; `strip_courtesy` removes `bhai` but not typo tokens; fuzzy threshold 60 never reached.

**Functions:** `ITEM_SYNONYMS`, `tokens_close`, `score_name_match`, `format_item_notes`.

---

### #17 — `2 burger chahye lekin aik ka order cancel ni karna…`

| Step | What happened |
|------|----------------|
| Prelude | Cart: 2× Zinger; `pending_poll` **more**. |
| 1 Incoming | Cart edit (cheese remove on second burger). |
| 2 Intent | Should be **cart modification**; not implemented. |
| 3 Agent | **`plan` was `None`** (inferred — rules branch not reached for reply). |
| 4 **Divergence** | `order_status_inquiry(user_text)` → **True** (`ni` + **`der` inside `order`**). |
| 5–7 | **`latest_order_for_customer`** → None (no placed order on this key). |
| 8 Reply | `order_status_reply(None)` → *“Is number par koi recent order nahi mila…”* |
| Cart | **Unchanged** 2× Zinger; still on `more` poll. |

**Functions:** `order_status_inquiry` (`cart.py` 551–569), `main.chat` 1328–1330, `latest_order_for_customer`.

---

### #18 — `same order repeat krdo but drink change krke 1 liter wali krdo`

| Step | What happened |
|------|----------------|
| Prelude | Order **RA-5E336066** placed; cart cleared. |
| 1 Incoming | Reorder + drink swap. |
| 3 Agent | `plan` **None** (inferred). |
| 4 **Divergence** | `order_status_inquiry` → **True** (substring **`der`** in **`order`**). |
| 5 | `latest_order_for_customer` → pending **RA-5E336066**. |
| 9 Reply | `order_status_reply(pending)` — ETA text; **no new cart**, no drink change. |

**Functions:** Same as #17; **no** `repeat_order` / `reorder` handler in repo (grep verified).

---

## 4. Architectural problems (verified)

| Question | Answer |
|----------|--------|
| Can agent output bypass rules validation? | **Yes.** Natural-language **`plan.reply`** can be returned or prefixed (`_agent_prefix`, lines 1307–1309, 1702–1703) **without** verifying cart line count. |
| Is AI text generated before cart mutations verified? | **Yes.** Prefix is computed from agent plan **before** `merge_cart` completes; polls can return with misleading prefix. |
| Do quantity and volume extraction conflict? | **Yes.** `VOLUME_RE` = litres only; **`ml` handled as quantity** via `QTY_RE`. `SIZE_WORDS` lists `500ml` but not used in `phrase_qty`. |
| Does fuzzy matching mis-fire? | **Yes.** Short tokens (`kar` → Karak Chai), generic **fries** → wrong SKU (Pizza Fries via LLM). `tokens_close` helps typos, not abbreviations. |
| Is cart modification explicitly classified? | **No.** Only `reset` on keywords `cancel`/`clear cart`; **`parse_order_request` `reset=True` on substring `cancel`** in #17 but never reached due to early order-status return when `plan is None`. |
| Do pending polls interfere? | **Yes.** Scenario 17: `pending_poll.kind=more` while user sends edit message; `order_status` short-circuits before poll-aware parse. |
| Can conversation state be inconsistent? | **Yes.** Cart, `pending_poll`, `pending_item`, agent prefix, and **placed orders** (cart cleared) are independent; reorder requests hit **order status** not cart rebuild. |

### Ordering of branches in `main.chat` (high impact)

When **`run_agent_turn` returns `None`**:

1. `order_status_inquiry` runs **before** the large `parse_order_request` block (`main.py` 1328 vs 1427).
2. Any message containing **`order`** can trigger status mode via **`"der" in low`** (substring of **“order”**).

When **agent returns a plan**:

1. `order_phrases` / `order_phrase` rewrite `user_text` then rules run — agent can still inject wrong kitchen lines.
2. Early `return save_turn` on `plan.reply` when **not** `messy_order` skips cart parsing entirely.

---

## 5. Recommended minimal fixes (do not implement in this audit)

Prioritize **cart correctness** over fluency.

| ID | Fix | Files | Severity |
|----|-----|-------|----------|
| F1 | In `phrase_qty`, strip `\d+\s*ml` (and similar) before `QTY_RE`; treat as size hint for Cold Drink | `cart.py` | P0 |
| F2 | Fix `order_status_inquiry`: word-boundary match for short tokens; **never** substring `der` inside `order` | `cart.py` | P1 |
| F3 | Run `order_status_inquiry` **after** ruling out cart-edit / multi-item order (`looks_like_multi_item_order`, `cart.lines`, pending_poll) | `main.py` | P1 |
| F4 | Do not treat Roman Urdu **`or`** as phrase separator when quantity+item pattern continues on both sides (or treat as `aur` only) | `cart.py` `split_order_phrases` | P1 |
| F5 | After `merge_cart`, **rebuild customer-facing item list from cart**, not agent `reply`; drop prefix if line counts differ | `main.py` | P1 |
| F6 | Add abbreviation map: `zngr`, `friz`, `crnchy` + `wrap`→Crunchy Madness | `cart.py` `ITEM_SYNONYMS` | P1 |
| F7 | Portion model: `adhi/adha` on fries → half size or qty 0.5 rule for applicable items | `cart.py` | P1 |
| F8 | Cart-edit intent: qty change, remove line, swap drink — **before** status/reorder handlers | new helper + `main.py` | P1 |
| F9 | Reorder: clone last `items_snapshot` to cart with explicit confirmation | `main.py` | P1 |
| F10 | Remove or narrow `is_confirmation` match on bare **`kar do`** (checkout false positive) | `main.py` | P1 |
| F11 | Phase 3J runner: force SQLite test DB or `restaurant_id` test tenant | `run_phase3j_stress.py` | Ops |

---

## 6. Regression tests required (per fix)

| Fix | Suggested test |
|-----|----------------|
| F1 | `phrase_qty("500ml coke")==1`; cart line qty 1 size 500ml Cold Drink |
| F2–F3 | Messages containing **“order”** but intent order **food** (#17, #18, #9) → **no** `order_status_reply`; cart rules run |
| F4 | #1 message → four phrases; all items resolved or clear polls |
| F5 | Agent mock claims 4 items, rules add 2 → reply lists **2** only |
| F6 | #12 → zngr→Thunder Zinger, crnchy wrap→Crunchy Madness |
| F7 | `adhi plain fries` → Plain Fries Regular or explicit half policy |
| F8 | #15 quantity update; #17 cheese instruction → clarify or cart flags |
| F9 | #18 → new cart matching last order with 1L drink |
| F10 | “4 kar do” without checkout context → not `is_confirmation` |
| F11 | Runner refuses postgres URL without `STRESS_ALLOW_PROD=1` |

Add cases to `backend/tests/test_core.py` (rules) and `test_agent_edge_messages.py` (agent+rules integration with mocks).

---

## 7. Remaining unknowns

| Item | Why unknown |
|------|-------------|
| Exact Groq/Gemini JSON plan per scenario | JSON not stored in `phase3j_stress_results.json` (only final reply). |
| Whether #15 Karak Chai came from agent `order_phrases` or a second rules pass | Rules-only parse gave **empty lines**; live cart required agent or alternate `user_text` rewrite — **high confidence agent**, not 100% without logged plan. |
| #11 Pizza Fries source without LLM log | Rules sim had **no match**; live implicates LLM or cache difference at test time. |
| Whether `MENU_CACHE` in offline re-parse exactly matched live ids during test | Re-parse used same `load_menu_cache()` against live DB; ids 39/106/89 aligned with API for failing scenarios. |

---

## 8. Severity ranking (correctness-first)

1. **P0 — #16 quantity 500** (billing).
2. **P0 — #15 wrong item/qty** (Karak Chai ×4).
3. **P1 — `order_status_inquiry` substring `der`** (breaks #9, #17, #18 and any “order” wording).
4. **P1 — Agent reply / cart mismatch #1**.
5. **P1 — Abbreviations #12**.
6. **P1 — Wrong fries SKU #11**.
7. **P2 — Test pollution on PostgreSQL** (operational).

---

## 9. Key source references

| Area | Path |
|------|------|
| Chat orchestration | `backend/app/main.py` (`chat`, ~1170–1706) |
| Rules / parsing | `backend/app/cart.py` (`parse_order_request`, `phrase_qty`, `split_order_phrases`, `order_status_inquiry`) |
| Agent plan | `backend/app/agent.py` (`run_agent_turn`, `ITEM_SYNONYMS` in cart) |
| Order lookup | `backend/app/main.py` (`latest_order_for_customer`, `order_status_reply`) |
| Test artifacts | `backend/tests/phase3j_stress_results.json`, `backend/scripts/run_phase3j_stress.py` |

---

*End of Phase 3J.1 root-cause report.*