# Ten agent task profiles
1 Chief Architect: ADRs, interfaces, gate review.
2 Semiconductor Researcher: process, yield, packaging literature.
3 RISC-V Engineer: ISA compliance, core selection and licensing.
4 NoC Engineer: routing, flow control, deadlock and traffic.
5 Memory Engineer: consistency, addressing, bandwidth and coherence.
6 Security Engineer: threat model, identity, enforcement and revocation.
7 Rust OS Engineer: boot ABI, drivers and integration contract.
8 RTL Engineer: synthesizable modules and interface assertions.
9 Verification Engineer: independent tests, counterexamples and reproducibility.
10 Physical Design Engineer: PDK constraints, timing, power and thermal assumptions.
Every task produces a scoped PR, evidence, limitations and review checklist. These profiles do not instantiate autonomous agents.

## Coordenação executiva

O papel Chief Architect é exercido pelo [Chief Architect Executivo](CHIEF_ARCHITECT.md). O [Technical Coordinator](COORDINATOR.md) integra a fila, responsáveis e handoffs. Consulte a [governança](../GOVERNANCE.md) para autoridade, supervisão e critérios de independência.
