# Knowledge Base Template (Per-Codebase Private)

> Copy to `work/<project>/knowledge/<module_or_project>.md` (paired with `knowledge.json`).
> Keep this file **local** to the lab machine—never upload private lab code or equations to external servers.

## Project Metadata
- **Project:** `<project.name>`
- **Legacy Language:** `<c | fortran | cpp | mixed>`
- **Source Map:** `dep_graph.json`

---

## Routine: `<routine_id>`
- **Source File & Lines:** `<file>:L<line_start>-L<line_end>`
- **Purpose:** `<1-2 sentences in plain English explaining what this routine computes>`
- **Human Confirmed:** `false` *(must be `true` before porting)*

### Inputs
| Name | Type | Shape / Indexing | Units | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `<var>` | `<double / real(8)>` | `<1D (n), 0-based or 1-based>` | `<K / m/s / dimensionless>` | `<constraints>` |

### Outputs
| Name | Type | Shape / Indexing | Units | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `<out>` | `<double / real(8)>` | `<1D (n)>` | `<same>` | `<mutated in-place or new buffer?>` |

### Governing Equations & Science
- `<equation or algorithm summary>`
- `<boundary conditions / conservation laws>`

### Numerical Risks & Porting Constraints
- `<stability conditions, division-by-zero guards, float precision, alias/in-place mutation risks>`

### Open Questions for Engineer
- [ ] **Q1:** `<question about unclear unit, boundary condition, or global variable>` — **Answer:** `pending`
