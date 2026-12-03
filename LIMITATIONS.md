# Limitations

This is an initial scaffold. It cannot fetch data, construct vintages or timing policies,
run integrity checks, test a signal, execute a leakage selfcheck, or generate reports.
`passport check` currently validates local passport declarations only; it cannot declare
a research run `OK`. Draft templates intentionally fail it.

Declared provenance is not verified provenance. Checking that a person signed a form
does not prove the statements, legal usability, absence of MNPI or identity of the signer.
Separate reviewer names are compared after trimming and case folding, not authenticated.

Stored retrieval timestamps prove when those bytes were retrieved, not what a source
returned years earlier. A historical pageview response is not historical availability
proof. Planned modeled timings must retain `rule_based` or `assumed` labels.

DuckDB storage is local and intended for one writer process. Raw bytes and SQL records
cannot share an atomic transaction. A failed SQL write may leave an unreferenced blob;
a terminated process during a file write can leave an incomplete file, which the next
retrieval rejects via hash verification rather than overwriting it. Raw responses may
contain sensitive data; this scaffold does not encrypt them or manage retention.

Statistical outcomes are not implemented. The v0.1 design does not issue a statistical
pass: multiplicity control and a locked holdout remain v0.2 work. Small samples, changing
source schemas and incorrect timing metadata can invalidate conclusions.
