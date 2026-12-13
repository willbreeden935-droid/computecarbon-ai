# Model cards

ComputeCarbon AI contains three "models" in the predictive sense. None is a trained machine-learning model yet.

## 1. Energy and emissions estimator
- **What it predicts:** electricity (kWh), operational CO2e, embodied CO2e and water for one AI call, as a range.
- **Method:** EcoLogits 0.12.0 bottom-up model (GPU energy per output token fitted on ML.ENERGY H100 measurements, server overhead, PUE, grid mix). Ported step by step to the website; unit test proves the port matches EcoLogits.
- **Inputs:** model, output tokens (EcoLogits does not model input tokens yet), provider PUE/WUE, grid factor.
- **Validation:** none against real provider meters (no provider publishes per-request energy). Google's disclosed median Gemini prompt (0.24 Wh) is shown for context on the Method page.
- **Known limits:** closed-model sizes are estimates; input-heavy tasks are under-counted; batch size, hardware and quantization of real deployments are unknown.
- **Label:** modeled.

## 2. Task success model (router input)
- **What it predicts:** probability a model completes a task type at the required quality.
- **Current method:** if benchmark results exist for that model and task type, the measured success rate; otherwise an **assumed** logistic curve on `capability_tier − difficulty`. Tiers are our editable judgment of provider positioning.
- **Validation:** the published Lab run covers four small open models only, so the large API models still use the assumption. The router always states which source it used.
- **Next:** train on Lab results for commercial models; compare with the assumed curve and with "always the premium model" (ROADMAP 8). Report the result even if ML does not beat the transparent rule.

## 3. Router (decision rule, not a learned model)
- **What it does:** among allowed models, keeps those whose own success plus escalation to the strongest allowed model reaches 90% (and own success ≥ 50%), then ranks expected cost, carbon and time with user weights. Expected cost includes the fallback call when the first try fails.
- **Constraints:** quality level, price limit, time limit, approved providers, data must stay local.
- **Known limits:** success inputs are assumed for API models; latency comes from EcoLogits' observed throughput, not from the user's account.

## Benchmark graders (measurement instrument)
Deterministic graders (number tolerance, exact label, required words with word limit, JSON field match with partial credit, executed Python unit tests). No model grades another model. Hedged answers that name several labels score zero. Writing quality beyond required facts is not assessed yet (human review planned).
