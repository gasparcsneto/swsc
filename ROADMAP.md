# Roadmap
0 Foundation: approve requirements, threat model and research protocol.
1 Literature and architecture: traceable primary sources, baseline alternatives, quantitative hypotheses and ADRs.
2 Simulator: deterministic mesh, traffic, queues, fault injection and policy enforcement; validate against analytic cases and independent simulator.
3 RTL: select licensed RISC-V core, implement small NoC and security endpoints; simulation and formal checks.
4 Kernel: boot minimal Rust payload, then assess existing Rust OS integration separately.
5 FPGA: validate reduced prototype, timing and resource use.
6 ASIC: PDK, synthesis, layout, signoff and external expert review.
7 Wafer integration: industrial feasibility, yield, packaging, power and thermal validation.
Each gate requires evidence and owner approval. No fabrication or spending implied.