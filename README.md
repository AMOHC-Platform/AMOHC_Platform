# Step 1 — Legacy HPC Source Storage, Dependency Graph & Knowledge Extractor

Clean implementation of **Step 1** only:

```text
[User] -> [App (Web UI / CLI)] -> [Storage (storage/jobs/<job_id>/)]
                                        │
                  ┌─────────────────────┴──────────────────────┐
                  ▼                                            ▼
      🔑 Dependency Graph ($0)                         Extractor Agent
   (Files, Triage, #ifdef, Libs,                  (Walks Wave 0 -> Wave N
      Call Graph, Waves)                         using Graph + Docs -> Knowledge Cards)
```

## Quickstart

```powershell
$env:PYTHONPATH = "src"

# 1. Start the Step 1 Web UI
python -m f2jax.cli serve --host 127.0.0.1 --port 8000

# 2. Or extract directly from CLI (local folder or GitLab URL)
python -m f2jax.cli extract benchmarks
python -m f2jax.cli extract https://gitlab.mpcdf.mpg.de/mjr/nscouette --git
```

## Running Tests

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```
