# Reckoning C03: provisional P1 implementation handoff

## Scope and status

- D1: equally weight eligible held-out families and model seeds 123–127.
- D2: require every specified family/seed paired cell for the complete-grid 3% primary fixed-corpus estimate; incomplete grids produce `not_estimable` and retain conditional observed-case descriptions.
- D3: **no** source-population significance test or confidence interval without authenticated independent source groups and a defensible sampling model; Holm over 8 co-primary method/outcome hypotheses is **proposed only**.
- D4: include the previously inspected Botnet/seed-123 pilot in fixed-corpus descriptions only if eligible; tag `pilot_informed=true`; provide a separately labeled leave-that-cell-out sensitivity with no independent-confirmation claim.

These changes are additive and strictly **provisional**. No scientific eligibility is newly established, no methods are trained, no test data are accessed and no campaign is frozen. The existing `config/claim_registry.json` (C01–C08) is deliberately **not** changed. The full eight-family registry and original historical release remain authoritative. This package is ready for user-local validation, not a release.

## Files (exact repository-relative installation paths)

1. `config/c03_atomic_claim_registry.provisional.json`: six atomic claim templates conforming to the repo's existing claim-registry parser.
2. `config/c03_inference_policy.provisional.json`: review state, metrics, D1–D4 policy, seed/method/budget universe, and prohibited source-inference status. `eligible_holdouts` deliberately remains `null` until P1 audits decide actual admissibility.
3. `src/ids_eval_framework/src/c03_inference.py`: data-free load/validation and descriptive aggregation only. Input `pairing_verified` is an **upstream assertion**, not authentication; the caller must independently verify actual aligned truth/prediction rows and seals before use.
4. `tests/test_c03_inference_contract.py`: generated-data and mutation tests.
5. `docs/RECKONING_C03_P1_INFERENCE_CONTRACT_v03.md`: D1–D4 decisions and scientific caveats.

## Safe, additive installation from the repository root (PowerShell)

Download the ZIP to your repository root and call it `C03_P1_D1_D4_PROVISIONAL_BUNDLE.zip`. The guard refuses to install over an existing destination, even if its bytes seem identical.

```powershell
$ErrorActionPreference = 'Stop'
$archive = (Resolve-Path '.\C03_P1_D1_D4_PROVISIONAL_BUNDLE.zip').Path
$destinations = @(
  'config\c03_atomic_claim_registry.provisional.json',
  'config\c03_inference_policy.provisional.json',
  'src\ids_eval_framework\src\c03_inference.py',
  'tests\test_c03_inference_contract.py',
  'docs\RECKONING_C03_P1_INFERENCE_CONTRACT_v03.md',
  'C03_PROVISIONAL_HANDOFF.md'
)
$existing = @($destinations | Where-Object { Test-Path $_ })
if ($existing.Count -gt 0) {
  throw "Existing destination(s), stopping without overwrite: $($existing -join ', ')"
}
Expand-Archive -LiteralPath $archive -DestinationPath '.' -ErrorAction Stop
$py = (Resolve-Path '.\.venv\Scripts\python.exe').Path
& $py -B -m pytest tests/test_c03_inference_contract.py tests/test_reckoning_claim_framework.py -q -p no:cacheprovider
if ($LASTEXITCODE -ne 0) { throw 'C03 P1 contract tests failed' }
& $py -B -m compileall -q src/ids_eval_framework/src/c03_inference.py tests/test_c03_inference_contract.py
if ($LASTEXITCODE -ne 0) { throw 'C03 compilation failed' }
Write-Host 'C03 PROVISIONAL CONTRACT ACCEPTANCE PASS'
```

Do not run model fitting, freeze steps, or statistical inference from this handoff. Because the package is additive, the checks must be run in your local repository and full integration is **not yet independently verified** by the assistant.

## Open before P3

- Resolve independently audited eligible held-out families and per-cell source provenance.
- Source authentication/label validity, value-level proxies and duplicate/group overlap, and genuine independent source units for formal inference.
- Complete the remaining P2 CICIDS partition/model and C07 method-fidelity gates.
- Approve an inferential model **only** if the source-unit and dependence evidence supports it. An inferential no-go is an acceptable scientific finding.
- Review and freeze a complete campaign design prospectively before future full experiment expansion.
