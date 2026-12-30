# C / B shared normaliser — design notes (draft, 2026-10-29, main session)

Status: draft for the C oracle M1 (`docs/experiments/2026-10-29-c-oracle.md`). Exploratory reading of
DEV READMEs/data + public READMEs (documentation only). Counts below from ad-hoc scripts run 2026-10-29.

## Findings
- **READMEs are template-generated and machine-readable.** Sections: `## File`, `## Cột trong \`F\``
  (or `\`F\`, sheet \`S\``), `## Quy ước`, sometimes `## Bảng`. Each column line is
  `- **<column>**: <role description>`. 44 READMEs (30 train + 14 public): 193 distinct role
  descriptions; the core vocabulary repeats (mã đơn 65, tên hàng 57, mã hàng 50, số lượng 42, đơn vị cơ
  bản 42, ngày bán 40, đơn giá 39, trạng thái đơn 39, thành tiền sau giảm 37, số lượng đã đổi ra đơn vị
  cơ bản 30, tên khách (Khách lẻ nếu không lưu) 28, …). `## Quy ước` lines are templated too
  (`Dữ liệu có đến hết <D>` 44/44; unit conversions as `- <item>: 1 <big> = <n> <base>`; returns as
  negative qty; lots; service fee; deliveries; debt terms; cost per unit; price history).
  → map columns to canonical roles by **README description**, not by column name.
- Long tail = new industries in public (phone shop: IMEI, trade-in, instalments, warranty; motorbike
  repair: jobs, mechanics, commission; mother & baby: aliases, loyalty points, promotions): one-off
  descriptions. Private adds more new industries → C covers the core; industry-specific questions
  fall back to B/A or abstain. "C on its covered subset + B" is the likely Gate-2 outcome.
- Format families in DEV (same underlying schema, different renderings): KiotViet-like multi-file
  export (biz_106/108/109/128), "Sổ chi tiết bán hàng" with banner rows (112/116/118/130),
  handwritten monthly ledgers with merged two-row headers (105/117), POS CSV sets
  (111/127: don_hang, chi_tiet_don, khach_hang, san_pham, thanh_toan), single flat sheet
  (102/103/107/113/114/125/126), invoice-only (110).
- Value noise: money `38,000` / `25.000đ` / `25k` / `45,000.0000`; qty `3 chai` (number + unit);
  dates `dd/mm/yyyy`, Excel serial (45689), `1 thg 1 2025`, datetime; banner rows and blank rows above
  the header; pivot-like status banner (biz_103 row 1); fill-down blanks inside an order (rulebook §8);
  walk-in spellings (`Khách lẻ`, `lẻ`, `kl`, `khách lẻ`, empty code); status vocab per shop
  (`đã lấy`, `đã xong`, `xong`, `completed`, `Đã hoàn thành`, …) → 4 statuses; returns as negative qty.

## Decisions (draft)
- The normaliser is **shared infrastructure**: B needs clean canonical tables as its helpers/data
  profile, C needs them for the executor → build it first; it is useful whichever wins Gate 2.
- Role dictionary built from **DEV READMEs only** (HOLDOUT = generalisation test; public READMEs not
  used to build it, to stay clear of designing features from test inputs). Unknown descriptions →
  unmapped (LLM mapping is a later option; per-business LLM output is a correlated T4/5090 risk).
- Canonical tables: orders, lines, items (+unit conversions), customers, payments, imports
  (+lines), price_history, deliveries, debt_terms, expenses, lots, inventory snapshot.
- Spec (JSON) ≈ metric × filters × period × group/rank × compare; executor implements rulebook §1–§10.

## Build order (M1)
1. README parser → {files, columns→descriptions, conventions, data_end}.
2. Table loader: header row = row matching the README column names best (skips banners, merges
   two-row headers), monthly sheets concatenated, value parsers above, fill-down within orders.
3. Description → role dictionary (DEV), canonical tables, status mapping, invariant checks (§3 of the
   oracle pre-reg).
4. Spec + executor; golden tests on development DEV questions (never the 100 oracle ids).
