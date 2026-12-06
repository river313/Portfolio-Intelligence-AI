# Reused Source Components Inventory & Provenance Ledger

**Capstone Repository:** `Portfolio-Intelligence-AI`  
**Audit Date:** 2026-12-06  
**Isolation Guarantee:** Source repositories `IREN-research` (`069b01b2928e42bc93559b0da941c2802032ddcc`) and `Project-2` (`6d7c9310583eb61aaf7316fe0a2738f6eee4d890`) were **not** modified, cleaned, or reset. Verbatim reference copies are archived in `legacy_reused/` with SHA-256 verification.

---

## 1. Exact Copied Modules & Cryptographic Hashes

| Archived Path | Original Repo & File | Source Commit / Working State | SHA-256 Hash | Reused Functions / Symbols |
|---|---|---|---|---|
| `legacy_reused/proforma_iren.py` | `IREN-research/Lab-10/proforma_iren.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `853A86C1EB732C8E057D4805706A4C1BAA86826B670A3631CBD2EFA1951C7633` | `OPENING_BS`, `ASSUMPTIONS`, `YEARS`, `run_proforma()`, `calculate_valuation()`, `run_all_tests()` |
| `legacy_reused/run_analysis_uncommitted.py` | `IREN-research/run_analysis.py` | `IREN-research@069b01b` + **uncommitted working copy** | `EC64C9E55452C94516FCB2D527F58D2C26FC72B8344389E6B0AD41A12FA5AEBD` | `calculate_fcff_valuation()`, `run_full_project_analysis()` |
| `legacy_reused/sensitivity_iren.py` | `IREN-research/Lab-11/sensitivity_iren.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `D3E0F7553591ACBAB325A820538EBD7B7C39A95841869011B695862BB0319658` | `DRIVER_1_SPEC`, `DRIVER_2_SPEC`, `execute_single_run()`, `run_sensitivity_suite()` |
| `legacy_reused/lab15_portfolio.py` | `IREN-research/Lab-15/portfolio.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `F257BBB0343431B3F739EA0C4CC8D0C3A3E7726CC4C74E0DC9451DAF0B9074BD` | `parse_prices_csv()` |
| `legacy_reused/asof.py` | `IREN-research/Lab-16/asof.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `BCCD2A47213021289D984BBAE83B93B0102121F6BD13FD181E93635C19D03E97` | `filter_point_in_time()`, `compute_ticker_signals()` |
| `legacy_reused/legend_sec.py` | `IREN-research/Lab-19/legend_sec.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `6AC841754C6DE8926316934B03E9D9FCB8FEF47825D422C360B9D1A4769A9522` | `lookup_cik()`, `fetch_company_facts()`, `extract_annual_metric_facts()`, `extract_legend_metrics()`, `evaluate_buffett_checks()`, `evaluate_graham_checks()`, `evaluate_burry_checks()`, `get_canonical_numbers()`, `detect_unsupported_numbers()` |
| `legacy_reused/beta.py` | `IREN-research/Project-1/analysis/beta.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `8759A46780C8409FAC9757EDB1871C14BA8B9FB572B2DABCE6B1BC393077D0A4` | `load_prices()`, `calculate_beta()` |
| `legacy_reused/pe_calculator.py` | `IREN-research/Lab-08/pe_calculator.py` | `IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc` (committed) | `442AC61D6D670BA9D05F6FB1D9233EE7FE62AD662D913D55CA5BE0FA54468A89` | `clean_and_validate_peers()`, `compute_peer_multiples()` |
| `legacy_reused/project2_portfolio.py` | `Project-2/modules/portfolio.py` | `Project-2@6d7c9310583eb61aaf7316fe0a2738f6eee4d890` (committed) | `1F42D62A40A441633D048B886E7569ECDE719622EC3C77D493A24140F66E2144` | `validate_correlation_matrix()`, `calculate_covariance_matrix()`, `calculate_expected_return()`, `calculate_portfolio_volatility()`, `calculate_reserve_eligible_allocation()`, `calculate_weighted_fee_drag()`, `calculate_rebalancing_drag()`, `calculate_inverse_volatility_weights()`, `calculate_downside_risk_metrics()`, `evaluate_portfolio()`, `optimize_portfolio()`, `evaluate_stop_conditions()`, `run_professor_known_answer_tests()` |
| `legacy_reused/project2_mandate.py` | `Project-2/modules/mandate.py` | `Project-2@6d7c9310583eb61aaf7316fe0a2738f6eee4d890` (committed) | `7F121F3ABACCDB90B59DFC1B3E476277888D4371C4FCBF283F418C9A600C3058` | `calculate_reserve_minimum()`, `evaluate_portfolio()`, `evaluate_sleeve_weights()`, `run_probe_test()` |
| `legacy_reused/project2_point_in_time.py` | `Project-2/modules/point_in_time.py` | `Project-2@6d7c9310583eb61aaf7316fe0a2738f6eee4d890` (committed) | `3F1B38C679D8FE30B7347F92CCAC9386E60C031C69F118DA7DB4EC91310FE19E` | `fetch_url_text()`, `parse_fred_csv()`, `download_fred_current()`, `download_alfred_vintage()`, `audit_point_in_time_series()`, `verify_dgs10_known_answer()` |

---

## 2. Explicit Uncommitted Code Notice

- `IREN-research/run_analysis.py` had uncommitted local edits relative to `069b01b` (`+225/-18` lines adding `ebit`, `tax`, `depr`, `capex`, `delta_wc`, `discount_factor` breakdown fields to `calculate_fcff_valuation()` and adding `print_financial_presentation()`).
- To preserve `IREN-research` completely untouched, the exact working-copy content was copied to `legacy_reused/run_analysis_uncommitted.py` with SHA-256 `EC64C9E55452C94516FCB2D527F58D2C26FC72B8344389E6B0AD41A12FA5AEBD`.
- All production capstone implementations will reside in `core/`, `ai/`, and `ui/` (repaired and parameterized), while `legacy_reused/` serves as an immutable provenance archive and regression reference.
