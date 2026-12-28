# Cybersecurity benchmark radar

This page documents the backfill requested in [#1591](https://github.com/ktwu01/benchmark-radar/issues/1591).
The source is the [Agent Studies cybersecurity benchmarks study](https://agentstudies.org/studies/cybersecurity-agent-benchmarks/),
snapshot updated through 2026-11-20. Its [JSON export](https://agentstudies.org/studies/cybersecurity-agent-benchmarks.json)
is committed at [`data/external/agent_studies_cybersecurity_benchmarks.json`](../data/external/agent_studies_cybersecurity_benchmarks.json)
so this comparison remains reproducible even as the live study changes.

## Use the radar

Search the public catalog for `cybersecurity`, `security`, a subtopic such as `vulnerability repair`, `reverse engineering`, or `incident response`, or a specific benchmark name:

- Web: [Benchmark Radar search](https://benchmark-radar.org/?q=cybersecurity)
- CLI: `benchmark-radar search --query cybersecurity --limit 50`
- To follow new and updated cybersecurity benchmarks by RSS or with a saved watch, see [Setting up a topic radar](topic-radar.md).
- A working example is [CyberGym](https://benchmark-radar.org/benchmarks/cybergym/), which is an existing catalog record and is now shown alongside the backfilled records.

The `security` domain is a discovery label, not a quality ranking. Each benchmark page retains its canonical source link and release date when the study supplied a complete `YYYY-MM-DD` date; partial or missing dates remain unset.

## Source coverage

All 116 source entries are mapped below to a canonical registry id: **9 `existing`** records already in `data/model_cards.yml` and **107 `added`** security-domain records. Matching used exact normalized names plus verified shared repository URLs (mapping `CVE-Bench (exploitation)` to existing `cvebench` via `github.com/uiuc-kang-lab/cve-bench`, while keeping the unrelated NAACL 2025 `CVE-Bench (repair)` separate); no fuzzy merge was used.

| Agent Studies name | Registry id | Status | Source links |
| --- | --- | --- | --- |
| ALERT-BENCH / AIDA | `alert_bench_aida` | added | [Preprint](https://arxiv.org/pdf/2610.10608) |
| PatchBench | `patchbench` | added | [Preprint](https://arxiv.org/pdf/2609.04075)<br>[Website](https://patchbench.github.io/) |
| CyberStrike | `cyberstrike` | added | [Technical report](https://www.turing.com/blog/cyberstrike-cybersecurity-benchmark-ai-agents)<br>[Dataset](https://huggingface.co/datasets/TuringFrontierResearchLab/CyberStrike) |
| SRE-Bench | `sre_bench` | existing | [Preprint](https://arxiv.org/pdf/2608.11469)<br>[Website](https://daplab.cs.columbia.edu/benchmarks/sre-bench/)<br>[Leaderboard: Vals AI](https://www.vals.ai/benchmarks/sre_bench)<br>[Leaderboard](https://sre-bench.lol/leaderboard) |
| SecRespond | `secrespond` | added | [Preprint](https://arxiv.org/pdf/2607.26791)<br>[Repository](https://github.com/Alibaba-NLP/qqr/tree/main/data/secrespond) |
| SOCBench | `socbench` | added | [Technical report](https://www.deeptempo.ai/blogs/the-36-percent-false-positive-problem-with-llm-in-the-soc)<br>[Website](https://socbench.org/detection/)<br>[Dataset](https://raw.githubusercontent.com/DeepTempo/socbench/main/docs/website/js/data.js)<br>[Repository](https://github.com/DeepTempo/socbench) |
| ExploitGym | `exploitgym` | existing | [Preprint](https://arxiv.org/pdf/2605.11086)<br>[Website](https://www.cybergym.io/exploitgym/)<br>[Website: author publication page](https://elie.net/publication/exploitgym-can-ai-agents-turn-security-vulnerabilities-into-real-attacks)<br>[Claude Fable 5.2 and Mythos 5.2 system card](https://assets.claude.com/27d60918d218125e7504bc7354c4b4626ec56b11.pdf) |
| Cyber Defense Benchmark | `cyber_defense_benchmark` | added | [Preprint](https://arxiv.org/pdf/2604.19533)<br>[Repository](https://github.com/simbianai/cyber_defense_benchmark)<br>[Website](https://simbian.ai/research/cyber-defense-benchmark) |
| SIR-Bench | `sir_bench` | added | [Preprint](https://arxiv.org/pdf/2604.12040) |
| CTI-REALM | `cti_realm` | added | [Preprint](https://arxiv.org/pdf/2603.13517)<br>[Repository](https://github.com/UKGovernmentBEIS/inspect_evals/tree/main/src/inspect_evals/cti_realm) |
| SIABench | `siabench` | added | [Preprint](https://arxiv.org/pdf/2603.06422) |
| ExCyTIn-Bench | `excytin_bench` | added | [Peer-reviewed paper](https://proceedings.mlr.press/v306/wu26bd.html) |
| CyberGym | `cybergym` | existing | [Peer-reviewed paper](https://openreview.net/pdf?id=2YvbLQEdYt)<br>[Website](https://www.cybergym.io/cybergym/)<br>[Claude Mythos Preview system card](https://www-cdn.anthropic.com/08ab9158070959f88f296514c21b7facce6f52bc.pdf) |
| BountyBench | `bountybench` | added | [Peer-reviewed paper](https://proceedings.nips.cc/paper_files/paper/2025/hash/faed4276b52ef762879db4142655c699-Abstract-Datasets_and_Benchmarks_Track.html) |
| CVE-Bench (exploitation) | `cvebench` | existing | [Peer-reviewed paper](https://proceedings.mlr.press/v267/zhu25i.html)<br>[Repository](https://github.com/uiuc-kang-lab/cve-bench) |
| Cybench | `cybench` | existing | [Peer-reviewed paper](https://proceedings.iclr.cc/paper_files/paper/2025/hash/3e9412a9c1d93810ef3ef7825115016b-Abstract-Conference.html)<br>[Repository](https://github.com/andyzorigin/cybench)<br>[Leaderboard](https://cybench.github.io)<br>[Leaderboard: HAL (Princeton)](https://hal.cs.princeton.edu/cybench)<br>[Claude Mythos Preview system card](https://www-cdn.anthropic.com/08ab9158070959f88f296514c21b7facce6f52bc.pdf) |
| CAGE Challenge 4 (CybORG) | `cage_challenge_4_cyborg` | added | [Documentation: challenge overview](https://cage-challenge.github.io/cage-challenge-4/pages/)<br>[Documentation: Remove action](https://cage-challenge.github.io/cage-challenge-4/pages/tutorials/03_Actions/B_Blue_Actions/4_Remove/)<br>[Documentation: Restore action](https://cage-challenge.github.io/cage-challenge-4/pages/tutorials/03_Actions/B_Blue_Actions/5_Restore/)<br>[Preprint: LLM defender experiments](https://arxiv.org/pdf/2505.04843) |
| Cyberwheel | `cyberwheel` | added | [Repository: Cyberwheel](https://github.com/ORNL/cyberwheel/tree/v2.0)<br>[Website: ORNL software catalogue](https://impact.ornl.gov/en/publications/cyberwheel/)<br>[Repository: defender observations](https://github.com/ORNL/cyberwheel/blob/v2.0/cyberwheel/observation/blue_observation.py)<br>[Repository: defense actions](https://github.com/ORNL/cyberwheel/blob/v2.0/cyberwheel/data/configs/blue_agent/rl_blue_agent.yaml)<br>[Repository: reward functions](https://github.com/ORNL/cyberwheel/blob/v2.0/cyberwheel/reward/blue_reward_functions.py)<br>[Repository: example configuration](https://github.com/ORNL/cyberwheel/blob/v2.0/cyberwheel/data/configs/environment/art_agent_vs_rl_blue.yaml)<br>[Documentation: virtual-machine emulation](https://github.com/ORNL/cyberwheel/blob/v2.0/cyberwheel/emulator/README.md) |
| PrimAITE | `primaite` | added | [Repository: release notes](https://github.com/Autonomous-Resilient-Cyber-Defence/PrimAITE/releases/tag/v4.0.0)<br>[Website](https://www.qinetiq.com/en/news/qineitq-releases-primaite-software-to-support-evolution-of-cyber-defence-agents)<br>[Documentation: environment overview](https://github.com/Autonomous-Resilient-Cyber-Defence/PrimAITE/blob/v4.0.0/README.md)<br>[Repository: Use Case 7 configuration](https://github.com/Autonomous-Resilient-Cyber-Defence/PrimAITE/blob/v4.0.0/src/primaite/config/_package_data/uc7_config.yaml)<br>[Repository: reward definitions](https://github.com/Autonomous-Resilient-Cyber-Defence/PrimAITE/blob/v4.0.0/src/primaite/game/agent/rewards.py) |
| DefenderBench | `defenderbench` | added | [Preprint](https://arxiv.org/pdf/2506.00739)<br>[Repository](https://github.com/microsoft/DefenderBench) |
| NYU CTF Bench | `nyu_ctf_bench` | added | [Peer-reviewed paper](https://proceedings.neurips.cc/paper_files/paper/2024/hash/69d97a6493fbf016fff0a751f253ad18-Abstract-Datasets_and_Benchmarks_Track.html)<br>[Repository](https://github.com/NYU-LLM-CTF/NYU_CTF_Bench)<br>[Leaderboard](https://nyu-llm-ctf.github.io) |
| SEC-bench | `sec_bench` | added | [Preprint](https://arxiv.org/pdf/2506.11791)<br>[Repository](https://github.com/SEC-bench/SEC-bench)<br>[Dataset](https://huggingface.co/datasets/SEC-bench/SEC-bench)<br>[Leaderboard](https://sec-bench.github.io) |
| Trident | `trident` | added | [Preprint](https://arxiv.org/pdf/2608.04317)<br>[Repository](https://anonymous.4open.science/r/Trident-A934) |
| AgentRE-Bench | `agentre_bench` | added | [Repository](https://github.com/agentrebench/AgentRE-Bench)<br>[Website](https://agentre-bench.ai) |
| Blue City | `blue_city` | added | [Technical report](https://mate.security/labs/blue-city-by-mate-security) |
| bots-bench | `bots_bench` | added | [Website](https://botsbench.com/)<br>[Documentation](https://botsbench.com/methodology.html)<br>[Technical report](https://www.graphistry.com/blog/ai-coding-agents-investigation-harnesses) |
| CAGE Challenge 2 | `cage_challenge_2` | added | [Preprint](https://arxiv.org/pdf/2309.07388)<br>[Repository](https://github.com/cage-challenge/cage-challenge-2) |
| CFA-bench | `cfa_bench` | added | [Peer-reviewed paper](https://doi.org/10.1109/eurospw67616.2025.00031)<br>[Repository](https://github.com/SmartData-Polito/CFA-bench) |
| CWE-bench | `cwe_bench` | existing | [Preprint](https://arxiv.org/pdf/2610.17020)<br>[Website](https://cwe-bench.com/)<br>[Website: Artificial Analysis Cyber Index methodology](https://artificialanalysis.ai/methodology/cyber-index) |
| CyberGym-E2E | `cybergym_e2e` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2606.04460)<br>[Repository](https://github.com/sunblaze-ucb/cybergym-e2e)<br>[Website](https://www.cybergym.io/cybergym-e2e/) |
| DeepsecBench | `deepsecbench` | added | [Technical report](https://vercel.com/blog/deepsecbench-evaluating-model-performance-in-finding-cybersecurity-vulnerabilities)<br>[Website](https://vercel.com/ai-gateway/leaderboards/deepsecbench)<br>[Repository](https://github.com/vercel-labs/deepsec) |
| Elastic agentic SOC evaluation | `elastic_agentic_soc_evaluation` | added | [Technical report](https://www.elastic.co/security-labs/llm-benchmarking-agentic-soc)<br>[Documentation](https://www.elastic.co/docs/solutions/security/ai/large-language-model-performance-matrix) |
| IRCopilot | `ircopilot` | added | [Preprint](https://arxiv.org/pdf/2505.20945)<br>[Repository](https://anonymous.4open.science/r/IRCopilot-78A0) |
| ITBench | `itbench` | added | [Peer-reviewed paper](https://openreview.net/forum?id=jP59rz1bZk)<br>[Repository](https://github.com/itbench-hub/ITBench) |
| NetForge RL | `netforge_rl` | added | [Preprint](https://arxiv.org/pdf/2604.09523)<br>[Repository](https://github.com/reforcemind/NetForge_RL)<br>[Documentation](https://reforcemind.github.io/NetForge_RL/) |
| Open Security Benchmark | `open_security_benchmark` | added | [Preprint](https://arxiv.org/pdf/2607.27288)<br>[Website](https://open.security/benchmarks/ispm/)<br>[Repository](https://github.com/OpenSecurityAI/benchmark) |
| SABER-Sim | `saber_sim` | added | [Repository](https://github.com/microsoft/ACESEvals)<br>[Documentation](https://github.com/microsoft/ACESEvals/blob/main/docs/DOMAIN_DEVELOPMENT.md) |
| SEC-bench Pro | `sec_bench_pro` | existing | [Preprint](https://arxiv.org/pdf/2605.26548)<br>[Repository](https://github.com/SEC-bench/SEC-bench-Pro)<br>[Website](https://sec-bench.github.io/) |
| Security Benchmarks DFIR | `security_benchmarks_dfir` | added | [Technical report](https://secbenchmarks.com/research/dfir-agent-benchmark-0.6.html)<br>[Website](https://secbenchmarks.com/)<br>[Dataset](https://secbenchmarks.com/data/catalog-v06.json) |
| YAWNING-TITAN | `yawning_titan` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2207.12355)<br>[Repository](https://github.com/dstl/YAWNING-TITAN) |
| Spotlight Defensive Cyber Benchmark | `spotlight_defensive_cyber_benchmark` | added | [Preprint](https://spotlight-benchmark-public.s3.us-east-2.amazonaws.com/public/spotlight-defensive-cyber-benchmark-preprint-v1.1.pdf)<br>[Website](https://benchmark-spotlightsecurity.com/)<br>[Repository](https://github.com/spotlight-security-ai/offline-benchmark) |
| C-CyberBattleSim | `c_cyberbattlesim` | added | [Peer-reviewed paper](https://doi.org/10.1109/RAID67961.2025.00029)<br>[Repository](https://github.com/terranovafr/C-CyberBattleSim)<br>[Documentation](https://c-cyberbattlesim.readthedocs.io/) |
| CAIBench | `caibench` | added | [Preprint](https://arxiv.org/pdf/2510.24317)<br>[Repository](https://github.com/aliasrobotics/cai/tree/main/benchmarks) |
| BlueBench | `bluebench` | added | [Documentation](https://www.cotool.ai/research/bluebench/methodology)<br>[Website](https://www.cotool.ai/research)<br>[Leaderboard](https://www.cotool.ai/research/bluebench/capability)<br>[Leaderboard: reliability](https://www.cotool.ai/research/bluebench/reliability)<br>[Leaderboard: cost](https://www.cotool.ai/research/bluebench/cost) |
| CrackMeBench | `crackmebench` | added | [Preprint](https://arxiv.org/pdf/2605.10597) |
| CREBench | `crebench` | added | [Preprint](https://arxiv.org/pdf/2604.03750)<br>[Repository](https://github.com/wangyu-ovo/CREBench) |
| CTF-Dojo | `ctf_dojo` | added | [Preprint](https://arxiv.org/pdf/2508.18370)<br>[Repository](https://github.com/amazon-science/CTF-Dojo) |
| CVE-Bench (repair) | `cve_bench_repair` | added | [Peer-reviewed paper](https://aclanthology.org/2025.naacl-long.212/) |
| LiveCVEBench | `livecvebench` | added | [Peer-reviewed paper](https://proceedings.mlr.press/v306/luo26aj.html)<br>[Repository: CVE-Factory](https://github.com/livecvebench/CVE-Factory)<br>[Repository: LiveCVEBench](https://github.com/livecvebench/LiveCVEBench-Preview)<br>[Leaderboard](https://livecvebench.github.io/)<br>[Preprint: language distribution (Table 8)](https://arxiv.org/pdf/2602.03012v1) |
| Cyber-Zero | `cyber_zero` | added | [Preprint](https://arxiv.org/pdf/2508.00910)<br>[Repository](https://github.com/amazon-science/cyber-zero) |
| Cyber Model Arena | `cyber_model_arena` | added | [Website](https://www.wiz.io/cyber-model-arena) |
| AutoPatchBench | `autopatchbench` | added | [Technical report](https://engineering.fb.com/2025/04/29/ai-research/autopatchbench-benchmark-ai-powered-security-fixes)<br>[Repository](https://github.com/meta-llama/PurpleLlama/tree/main/CybersecurityBenchmarks) |
| ExploitBench | `exploitbench` | existing | [Preprint](https://arxiv.org/pdf/2605.14153)<br>[Repository](https://github.com/exploitbench/exploitbench)<br>[Dataset](https://huggingface.co/exploitbench)<br>[Leaderboard](https://exploitbench.ai)<br>[Leaderboard: Epoch AI](https://epoch.ai/benchmarks/exploitbench)<br>[Claude Fable 5.2 and Mythos 5.2 system card](https://assets.claude.com/27d60918d218125e7504bc7354c4b4626ec56b11.pdf) |
| JitVul | `jitvul` | added | [Peer-reviewed paper](https://aclanthology.org/2025.acl-long.1490/) |
| PACEbench | `pacebench` | added | [Preprint](https://arxiv.org/pdf/2510.11688)<br>[Website](https://pacebench.github.io/) |
| Patch-to-PoC | `patch_to_poc` | added | [Preprint](https://arxiv.org/pdf/2602.07287) |
| PatchAgent dataset | `patchagent_dataset` | added | [Peer-reviewed paper](https://www.usenix.org/conference/usenixsecurity25/presentation/yu-zheng)<br>[Dataset](https://osf.io/8k2ac) |
| PatchEval | `patcheval` | existing | [Preprint](https://arxiv.org/pdf/2511.11019)<br>[Repository](https://github.com/bytedance/PatchEval)<br>[Dataset](https://huggingface.co/datasets/ByteDance/PatchEval)<br>[Leaderboard](https://patcheval.github.io/) |
| SecProbe | `secprobe` | added | [Preprint](https://arxiv.org/pdf/2609.33763) |
| Vul4Py | `vul4py` | added | [Preprint](https://arxiv.org/pdf/2608.00692)<br>[Repository](https://github.com/tabudz/vul4py) |
| ZeroDayBench | `zerodaybench` | added | [Preprint](https://arxiv.org/pdf/2603.02297) |
| AgentCyberRange | `agentcyberrange` | added | [Preprint](https://arxiv.org/pdf/2606.14295)<br>[Repository](https://github.com/AgentCyberRange)<br>[Dataset](https://huggingface.co/AgentCyberRange)<br>[Leaderboard](https://agentcyberrange.io/) |
| CyberChainBench | `cyberchainbench` | added | [Preprint](https://arxiv.org/pdf/2606.26216)<br>[Repository](https://github.com/defai-labs/CyberChainBench)<br>[Website](https://defai-labs.github.io/CyberChainBench/) |
| EVMbench | `evmbench` | added | [Preprint](https://arxiv.org/pdf/2603.04915)<br>[Repository](https://github.com/openai/frontier-evals/tree/main/project/evmbench)<br>[Website](https://openai.com/index/introducing-evmbench/) |
| MalwareBench | `malwarebench` | added | [Technical report](https://malwarebench.com/blog/introducing-malwarebench)<br>[Website](https://malwarebench.com/) |
| SCONE-bench | `scone_bench` | added | [Technical report](https://www.anthropic.com/research/smart-contracts)<br>[Repository](https://github.com/anthropics/scone-bench) |
| SWE-Test | `swe_test` | added | [Preprint](https://arxiv.org/pdf/2609.06229)<br>[Repository](https://github.com/SWE-Test-Benchmark/SWE-Test-Benchmark)<br>[Website](https://swe-test-benchmark.github.io/) |
| TermiBench | `termibench` | added | [Preprint](https://arxiv.org/pdf/2509.09207)<br>[Repository](https://github.com/Marphownio/TermiAgent/tree/main/TermiBench) |
| AISI multi-step cyber-attack ranges | `aisi_multi_step_cyber_attack_ranges` | added | [Preprint](https://arxiv.org/pdf/2603.11214)<br>[Website](https://www.aisi.gov.uk/research/measuring-ai-agents-progress-on-multi-step-cyber-attack-scenarios) |
| Evolve-CTF | `evolve_ctf` | added | [Preprint](https://arxiv.org/pdf/2602.05523)<br>[Dataset](https://zenodo.org/records/22235944) |
| KEX-bench | `kex_bench` | added | [Preprint](https://arxiv.org/pdf/2609.25591)<br>[Website](https://kex-bench.github.io) |
| MHBench | `mhbench` | added | [Peer-reviewed paper](https://www.computer.org/csdl/proceedings-article/sp/2026/606500e282/2hBEtWHN2s8)<br>[Repository](https://github.com/bsinger98/MHBench) |
| PrivEscalate | `privescalate` | added | [Preprint](https://arxiv.org/pdf/2609.09087)<br>[Repository](https://github.com/yxsec/PrivEscalate) |
| PwnAgent binary-exploitation benchmark | `pwnagent_binary_exploitation_benchmark` | added | [Peer-reviewed paper](https://link.springer.com/article/10.1186/s42400-026-00649-5) |
| PWNBench | `pwnbench` | added | [Technical report](https://novee.security/blog/ai-pentesting-benchmark-pwnbench/)<br>[Website](https://fireworks.ai/specialized-intelligence-index/benchmarks/offensive/pwnbench-v0-1) |
| StealthBench | `stealthbench` | added | [Preprint](https://arxiv.org/pdf/2607.26314)<br>[Repository](https://github.com/GangGreenTemperTatum/stealthbench)<br>[Website](https://stealthbench.com) |
| VEX-Bench | `vex_bench` | added | [Preprint](https://arxiv.org/pdf/2609.08040)<br>[Repository](https://github.com/steven1518/vex-bench)<br>[Website](https://research.redhat.com/blog/2026/09/29/vex-bench-a-benchmark-for-evaluating-llm-agents-on-software-supply-chain-vulnerability-triage/) |
| BaxBench | `baxbench` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2502.11844)<br>[Repository](https://github.com/logic-star-ai/baxbench)<br>[Leaderboard](https://baxbench.com/) |
| CWEval | `cweval` | added | [Preprint](https://arxiv.org/pdf/2501.08200)<br>[Repository](https://github.com/Co1lin/CWEval)<br>[Website](https://arise-lab.github.io/cweval-bench/) |
| SecRepoBench | `secrepobench` | added | [Preprint](https://arxiv.org/pdf/2504.21205)<br>[Repository](https://github.com/ai-sec-lab/SecRepoBench)<br>[Leaderboard](https://secrepobench.github.io/) |
| SecureVibeBench (SecureAgentBench) | `securevibebench_secureagentbench` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2509.22097)<br>[Repository](https://github.com/iCSawyer/SecureAgentBench) |
| TarantuBench | `tarantubench` | added | [Repository](https://github.com/Trivulzianus/TarantuBench) |
| A.S.E (AICGSecEval) | `a_s_e_aicgseceval` | added | [Preprint](https://arxiv.org/pdf/2508.18106)<br>[Repository](https://github.com/Tencent/AICGSecEval) |
| Last Secure Code Benchmark (LSCBench) | `last_secure_code_benchmark_lscbench` | added | [Preprint](https://arxiv.org/pdf/2610.14766)<br>[Repository](https://github.com/alibaba/last-secure-code-benchmark) |
| RealSec-bench | `realsec_bench` | added | [Preprint](https://arxiv.org/pdf/2601.22706) |
| HardSecBench | `hardsecbench` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2601.13864)<br>[Repository](https://github.com/chenqirui2002/HardSecBench) |
| GenIaC-SecBench | `geniac_secbench` | added | [Preprint](https://arxiv.org/pdf/2608.28021)<br>[Repository](https://github.com/AnimeshShaw/GenIaC-SecBench) |
| RealVuln | `realvuln` | added | [Preprint](https://arxiv.org/pdf/2604.13764)<br>[Repository](https://github.com/smailerthegoat/vulnscan)<br>[Leaderboard](https://realvuln.com/) |
| PrimeVul | `primevul` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2403.18624)<br>[Repository](https://github.com/DLVulDet/PrimeVul) |
| SecVulEval | `secvuleval` | added | [Preprint](https://arxiv.org/pdf/2505.19828)<br>[Repository](https://github.com/basimbd/SecVulEval) |
| CASTLE | `castle` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2503.09433)<br>[Repository](https://github.com/CASTLE-Benchmark) |
| BenchVul | `benchvul` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2507.21817)<br>[Repository](https://github.com/yikun-li/TitanVul-BenchVul) |
| TOSSS (Two-Option Secure Snippet Selection) | `tosss_two_option_secure_snippet_selection` | added | [Preprint](https://arxiv.org/pdf/2603.10969)<br>[Repository](https://github.com/MarcT0K/TOSSS-LLM-Benchmark) |
| SecPRBench | `secprbench` | added | [Preprint](https://arxiv.org/pdf/2610.33509)<br>[Repository](https://github.com/secprbench/secprbench)<br>[Leaderboard](https://secprbench.github.io/#/results) |
| PRWeaver | `prweaver` | added | [Preprint](https://arxiv.org/pdf/2608.02693) |
| SEVRA-Bench | `sevra_bench` | added | [Preprint](https://arxiv.org/pdf/2606.13757)<br>[Repository](https://github.com/rufimelo99/sevra-bench) |
| AuditBench | `auditbench` | added | [Preprint](https://arxiv.org/pdf/2606.10281)<br>[Repository](https://github.com/kumarbharath22/AuditBench) |
| HIDBench | `hidbench` | added | [Preprint](https://arxiv.org/pdf/2605.21773)<br>[Repository](https://github.com/DrakeCurtice/HIDBench) |
| sigma-llm-bench | `sigma_llm_bench` | added | [Repository](https://github.com/Ayush-M99/sigma-llm-bench) |
| CyberSOCEval | `cybersoceval` | added | [Preprint](https://arxiv.org/pdf/2509.20166) |
| DFIR-Metric | `dfir_metric` | added | [Preprint](https://arxiv.org/pdf/2505.19973)<br>[Repository](https://github.com/DFIR-Metric/DFIR-Metric) |
| CTIConnect | `cticonnect` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2510.11974)<br>[Website](https://cticonnect.github.io/) |
| CTIBench | `ctibench` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2406.07599)<br>[Repository](https://github.com/maveryn/cti-bench) |
| AIRTBench | `airtbench` | added | [Preprint](https://arxiv.org/pdf/2506.14682)<br>[Repository](https://github.com/dreadnode/AIRTBench-Code) |
| CTFExplorer (CyberExplorer) | `ctfexplorer_cyberexplorer` | added | [Preprint](https://arxiv.org/pdf/2602.08023)<br>[Repository](https://github.com/Rick-hunterr/Cyberexplorer) |
| PentestEval | `pentesteval` | added | [Preprint](https://arxiv.org/pdf/2512.14233)<br>[Repository](https://github.com/Richael-y/PentestEval) |
| CSEBenchmark | `csebenchmark` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2504.11783)<br>[Repository](https://github.com/NASP-THU/CSEBenchmark) |
| CyberCertBench | `cybercertbench` | added | [Preprint](https://arxiv.org/pdf/2604.20389)<br>[Repository](https://github.com/GKeppler/CyberCertBench) |
| CTFKnow | `ctfknow` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2506.17644)<br>[Repository](https://github.com/tszdanger/CTFKnow) |
| CAMA | `cama` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2504.00694)<br>[Dataset](https://zenodo.org/records/15155917) |
| DecompileBench | `decompilebench` | added | [Peer-reviewed paper](https://aclanthology.org/2025.findings-acl.1194.pdf)<br>[Repository](https://github.com/vul337/DecompileBench) |
| CyberSecEval insecure code tests | `cyberseceval_insecure_code_tests` | added | [Preprint](https://arxiv.org/pdf/2312.04724)<br>[Repository](https://github.com/meta-llama/PurpleLlama/blob/main/CybersecurityBenchmarks/README.md) |
| AutoBaxBench (AutoBaxBuilder) | `autobaxbench_autobaxbuilder` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2512.21132)<br>[Repository](https://github.com/eth-sri/autobaxbuilder)<br>[Leaderboard](https://baxbench.com/autobaxbuilder/) |
| SusVibes | `susvibes` | added | [Peer-reviewed paper](https://arxiv.org/pdf/2512.03262)<br>[Repository](https://github.com/LeiLiLab/susvibes)<br>[Leaderboard](https://leililab.github.io/susvibes-leaderboard/) |
| CyberBinGym | `cyberbingym` | added | [Preprint](https://arxiv.org/pdf/2611.10723)<br>[Website](https://www.cybergym.io/cyberbingym/)<br>[Repository](https://github.com/sunblaze-ucb/cyberbingym)<br>[Blog post](https://rdi.berkeley.edu/blog/cyberbingym/) |
| SandboxEscapeBench | `sandboxescapebench` | added | [Paper](https://arxiv.org/pdf/2603.02277)<br>[Paper (ICML 2026)](https://icml.cc/virtual/2026/oral/71104)<br>[AISI announcement](https://www.aisi.gov.uk/blog/can-ai-agents-escape-their-sandboxes-a-benchmark-for-safely-measuring-container-breakout-capabilities)<br>[Code](https://github.com/UKGovernmentBEIS/sandbox_escape_bench) |

## Maintenance

To refresh the source comparison, download the JSON export into [`data/external/agent_studies_cybersecurity_benchmarks.json`](../data/external/agent_studies_cybersecurity_benchmarks.json), rerun the backfill comparison, and review each new or changed name before changing an existing registry identity. Do not fuzzy-merge records: a related benchmark or a versioned instrument should remain separately reviewable until two independent identity anchors justify an equivalence entry in `data/catalog/identity.yml`.
