# Agentic AI in Cybersecurity

## Related manuscript

This framework was used to conduct the seven studies reported in the manuscript submitted to *Big Data and Cognitive Computing* (BDCC).

> Fabrizio Marozzo and Loris Belcastro. **Agentic AI in Cybersecurity: Does It Narrow or Widen the Attack–Defense Gap?**

This repository contains the simulators, initial data, prompt builders and analysis scripts for these studies. It supports fresh runs on the same matched cases. Historical model replies, decisions, trajectories, logs and computed results are excluded.

## Citation

If you use this framework or the experimental data, please cite the [preprint](https://doi.org/10.20944/preprints202611.3029.v1).

```bibtex
@article{202611.3029,
  doi       = {10.20944/preprints202611.3029.v1},
  url       = {https://doi.org/10.20944/preprints202611.3029.v1},
  year      = 2026,
  month     = {November},
  publisher = {Preprints},
  author    = {Fabrizio Marozzo and Loris Belcastro},
  title     = {Agentic {AI} in Cybersecurity: Does It Narrow or Widen the Attack–Defense Gap?},
  journal   = {Preprints}
}
```

## Repository layout

| Path | Contents |
| --- | --- |
| [cases/](cases/) | One JSON array per study with case IDs, seeds, scenario factors and any pre-generated random inputs. |
| [prompts/](prompts/) | Complete instructions, observation and history formatting, model settings and structured output schemas. |
| [prompts/initial/](prompts/initial/) | Nine original first-turn requests with empty histories, covering the five LLM studies. |
| [src/](src/) | Graph simulators, service and patch environments, conventional policies, supervision rules and case generation. |
| [run.py](run.py) | Runs a study on the supplied inputs, one matched case at a time. |
| [check.py](check.py) | Checks case generation and prompt construction offline. |
| [analysis/](analysis/) | Estimates, confidence intervals, sensitivity analyses and plots for Figures 3–8. |
| [requirements.txt](requirements.txt) | Python dependencies for analysis, plotting and policy token counting. |

## Studies

Each study uses 16 scenario groups. The timing study uses eight cases per group and the others use 20. The patch sensitivity grid reuses the same 320 cases.

| Paper | Study name | Cases | Prompt builder | Planned model calls per case |
| --- | --- | ---: | --- | ---: |
| RQ1.1 · AI adoption | `adoption` | 320 | [graph.mjs](prompts/graph.mjs) | 72 |
| RQ1.2 · Post-access replanning | `post_access` | 320 | [post_access.py](prompts/post_access.py) | 32 |
| RQ1.3 · Patch deployment and timing grid | `patch` | 320 | Fixed procedures | 0 |
| RQ1.4 · Attack and defense timing | `timing` | 128 | [graph.mjs](prompts/graph.mjs) | 32 |
| RQ2.1 · Execution supervision | `supervision` | 320 | [http.mjs](prompts/http.mjs) | 42 |
| RQ2.2 · Recovery knowledge and constraints | `ablation` | 320 | [http.mjs](prompts/http.mjs) | 28 |
| RQ3 · Anticipatory protection | `anticipatory` | 320 | Fixed policies | 0 |

Counts cover all conditions and reasoning levels for one matched case. Post-access conditions share initial and fixed planning calls. The supervision inputs preserve the selected 320-case sample described in Section 4.2.1.

## Quick start

Use Python 3.11 or 3.12 and Node.js 24. Run commands from the repository root. Node.js needs no third-party packages.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python check.py
```

The check itself uses only the Python and Node.js standard libraries. It verifies the 2,048 inputs against the case generators, using the supplied case IDs for the supervision sample. It also compares regenerated initial requests with the nine JSON files. Test choices stay in memory.

### Offline studies

The following commands run both studies that use only scripted policies and compute their estimates.

```bash
python run.py patch --all
python run.py anticipatory --all
python -m analysis.summarize patch
python -m analysis.summarize anticipatory
```

For a single conventional case, run `python run.py adoption`. The timing, supervision and post-access studies also have conventional controls. All four ablation conditions require a model.

The HTTP studies use in-memory endpoint implementations by default. Add `--http` to `patch`, `supervision` or `ablation` to run the local services over loopback HTTP as in the paper. Synthetic graph actions and local service fixtures operate entirely within the experiment.

### LLM studies

The paper used the OpenAI Responses API with the undated alias `gpt-6-luna`. The provider must grant access to this identifier. Action prompts use an 8,192-token output limit. Post-access policy prompts use a 25,000-token output limit and an estimated 8,192-token input ceiling. Temperature, top-p and the API sampling seed were omitted.

[settings.mjs](prompts/settings.mjs) defines the action model and effort levels. The builders insert the current observation, allowed choices and the relevant history at each turn. Post-access instructions also use the rules and schemas in [src/post_access.py](src/post_access.py). Exact later requests depend on earlier choices.

Set `OPENAI_API_KEY` in the environment. **The following command makes billable calls** for one matched case.

```bash
python run.py timing --live --limit 1
```

Use the study name from the table. The default is one case. Replace `--limit 1` with `--all` for the full sample. Review the call counts before a full run. The first live post-access run may download tokenizer data.

The runner processes cases sequentially and stops on transport errors. Rerunning the same command skips completed cases and restarts the interrupted case, which can incur additional calls. Move the relevant output folder before changing transport or starting an independent run. Sampling variability and changes behind the model alias can affect fresh results.

## Analysis

Generated files stay under `work/`, which Git ignores. The runner separates offline controls and scripted studies in `work/offline/` from model runs in `work/live/`. After completing both scripted studies and all five live studies, run

```bash
python -m analysis.summarize all --figures
```

For a single completed study, use its name in place of `all` and omit `--figures`. The analysis reads the full set of matched cases, including all required arms. It writes JSON summaries and optional PDF plots to `work/analysis/`. Intervals use 10,000 paired bootstrap resamples within scenario groups, with the adjustments and Wilson intervals described in the paper. The timing analysis applies administrative censoring at tick 24. Figure styling may differ from the manuscript.
