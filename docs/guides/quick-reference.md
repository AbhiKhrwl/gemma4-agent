# Competition Notes & Quick Reference

## Competition Link
https://www.kaggle.com/competitions/gemma-4-developer-agent

## How To Submit

### Step 1: Create ZIP (already done)
```bash
cd ~/PycharmProjects/gemma4-agent/submission
zip -r ../submission.zip . -x '*.DS_Store'
```

### Step 2: Upload ZIP to Kaggle as Dataset
1. Go to https://www.kaggle.com/datasets → "New Dataset"
2. Upload `submission.zip`
3. Name it something like "gemma4-agent-v1"
4. Make it PRIVATE

### Step 3: Create Notebook
1. Go to competition page → "Code" tab → "New Notebook"
2. Add your dataset (the one you just uploaded)
3. The competition provides an `inference.py` script that:
   - Unzips your submission
   - Starts the Gemma 4 model on 4x L4 GPUs
   - Runs the agent on each bug
   - Produces `submission.parquet`
4. Enable GPU (4x L4 if available, or T4x2)
5. Run & Submit

### Step 4: Check Score
- Score = Resolution Rate = (bugs fixed) / (total bugs)
- Higher is better (0.0 to 1.0)

---

## Key Numbers

| Metric | Value |
|--------|-------|
| Total practice bugs | 129 |
| Model | gemma-4-31b-it-qat-w4a16-ct |
| GPU | 4x NVIDIA L4 (96 GB total) |
| Context window | 32,768 tokens |
| Competition time limit | 12 hours |
| Our time per bug | 4 minutes |
| Our tool calls per bug | 40 |
| Submission size limit | 3 GB |
| Our submission size | 174 KB |

## What We Changed From Baseline

| File | Change | Why |
|------|--------|-----|
| eval_config.yaml | 1 min → 4 min, 10 calls → 40 | Baseline was crippled |
| sampling.yaml | temp 0.2 → 0.1 | More deterministic |
| system.md | Full rewrite | Better prompt engineering |
| analyzer.md | Enhanced | Structured output + budget discipline |
| agent.yaml | NO CHANGE | Structure is correct |
| adapters/ | NO CHANGE | Dummy LoRA, train later |

## Post-Score Action Plan

| Score Range | Meaning | Next Action |
|------------|---------|-------------|
| 0.00 | Format error or crash | Check logs, fix YAML |
| 0.01-0.05 | 1-6 bugs solved | Prompt is weak, improve strategy |
| 0.05-0.15 | 6-20 bugs solved | Decent start, optimize budget + prompt |
| 0.15-0.25 | 20-32 bugs | Competitive! Fine-tune LoRA |
| 0.25+ | 32+ bugs | Top tier. Multi-agent optimization |
