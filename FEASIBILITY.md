# Can Gemma read the drawings?

**ERROR: some calls failed, so there is no verdict**

Model: `gemma-4-26b-a4b-it`. A run passes when each wall tag's total length is within 5%, every door and window count is exact, every tag type is right, and the rooms and columns are counted right.

| Sample | Kind | Run | Result | Exact dimensions | Slab area error | Time | Runs agree | Notes |
|---|---|---|---|---|---|---|---|---|
| plan_v1 | cad | 1 | FAIL | 5/5 | 0.0% | 25.1 s | n/a | W1 count 3, expected 0 |
| plan_v1_scan | scan | 1 | pass | 5/5 | 0.0% | 32.4 s | n/a |  |
| plan_v2 | cad | 1 | ERROR |  |  |  |  | ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.', 'status': 'UNAVAILABLE'}} |
| plan_v3 | cad | 1 | FAIL | 7/7 | 0.0% | 26.4 s | n/a | W1 count 3, expected 0 |
| plan_v3_scan | scan | 1 | FAIL | 7/7 | 0.0% | 28.7 s | n/a | W2 count 1, expected 0 |
| plan_v4 | cad | 1 | ERROR |  |  |  |  | ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.', 'status': 'UNAVAILABLE'}} |
