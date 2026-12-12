# Action Runtime Breakdown

`pair_total_seconds` is the production profile's full operator-pair span. Repair columns are observer repair-phase timings; they are the only available per-call distribution and are not mislabeled as full-pair time.

## Requested 20 / actual 20

| Action | Destroy | Repair | Calls | Pair total s | Repair total s | Repair mean s | Repair max s |
|---:|---|---|---:|---:|---:|---:|---:|
| 0 | Random | Global | 2 | 3.051 | 2.894 | 1.447 | 1.942 |
| 1 | Random | Local | 3 | 3.776 | 3.688 | 1.229 | 1.940 |
| 2 | Random | Regret | 3 | 230.308 | 230.232 | 76.744 | 119.484 |
| 3 | Random | Cascade | 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 4 | Greedy | Global | 3 | 5.312 | 4.841 | 1.614 | 2.875 |
| 5 | Greedy | Local | 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 6 | Greedy | Regret | 1 | 13.317 | 13.150 | 13.150 | 13.150 |
| 7 | Greedy | Cascade | 1 | 0.428 | 0.281 | 0.281 | 0.281 |
| 8 | Related | Global | 1 | 1.188 | 1.147 | 1.147 | 1.147 |
| 9 | Related | Local | 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 10 | Related | Regret | 1 | 29.341 | 29.316 | 29.316 | 29.316 |
| 11 | Related | Cascade | 1 | 0.056 | 0.033 | 0.033 | 0.033 |
| 12 | Cascade | Global | 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 13 | Cascade | Local | 3 | 12.060 | 11.519 | 3.840 | 8.773 |
| 14 | Cascade | Regret | 0 | 0.000 | 0.000 | 0.000 | 0.000 |
| 15 | Cascade | Cascade | 1 | 0.049 | 0.019 | 0.019 | 0.019 |

## Requested 100 / actual 100

| Action | Destroy | Repair | Calls | Pair total s | Repair total s | Repair mean s | Repair max s |
|---:|---|---|---:|---:|---:|---:|---:|
| 0 | Random | Global | 6 | 22.933 | 20.570 | 3.428 | 4.667 |
| 1 | Random | Local | 8 | 28.897 | 28.529 | 3.566 | 16.772 |
| 2 | Random | Regret | 12 | 1328.367 | 1328.003 | 110.667 | 572.661 |
| 3 | Random | Cascade | 5 | 0.749 | 0.614 | 0.123 | 0.249 |
| 4 | Greedy | Global | 4 | 20.106 | 19.189 | 4.797 | 16.358 |
| 5 | Greedy | Local | 8 | 3.851 | 2.211 | 0.276 | 0.477 |
| 6 | Greedy | Regret | 6 | 127.236 | 125.800 | 20.967 | 87.550 |
| 7 | Greedy | Cascade | 4 | 1.883 | 1.132 | 0.283 | 0.690 |
| 8 | Related | Global | 8 | 22.274 | 21.949 | 2.744 | 12.225 |
| 9 | Related | Local | 5 | 3.516 | 3.382 | 0.676 | 1.347 |
| 10 | Related | Regret | 4 | 150.372 | 150.243 | 37.561 | 73.286 |
| 11 | Related | Cascade | 9 | 0.933 | 0.592 | 0.066 | 0.248 |
| 12 | Cascade | Global | 5 | 24.495 | 24.265 | 4.853 | 5.557 |
| 13 | Cascade | Local | 7 | 34.891 | 33.985 | 4.855 | 14.606 |
| 14 | Cascade | Regret | 6 | 841.775 | 841.584 | 140.264 | 240.111 |
| 15 | Cascade | Cascade | 3 | 0.250 | 0.152 | 0.051 | 0.074 |

## Requested 300 / actual 161

| Action | Destroy | Repair | Calls | Pair total s | Repair total s | Repair mean s | Repair max s |
|---:|---|---|---:|---:|---:|---:|---:|
| 0 | Random | Global | 11 | 35.119 | 34.543 | 3.140 | 9.586 |
| 1 | Random | Local | 11 | 15.286 | 14.905 | 1.355 | 5.253 |
| 2 | Random | Regret | 16 | 1622.241 | 1621.696 | 101.356 | 308.458 |
| 3 | Random | Cascade | 7 | 1.074 | 0.803 | 0.115 | 0.338 |
| 4 | Greedy | Global | 7 | 24.542 | 22.798 | 3.257 | 18.115 |
| 5 | Greedy | Local | 10 | 4.697 | 2.670 | 0.267 | 0.444 |
| 6 | Greedy | Regret | 13 | 177.550 | 175.250 | 13.481 | 59.727 |
| 7 | Greedy | Cascade | 9 | 7.970 | 6.222 | 0.691 | 1.227 |
| 8 | Related | Global | 12 | 17.020 | 16.602 | 1.383 | 2.721 |
| 9 | Related | Local | 8 | 5.570 | 5.298 | 0.662 | 1.269 |
| 10 | Related | Regret | 10 | 436.087 | 435.789 | 43.579 | 136.081 |
| 11 | Related | Cascade | 10 | 0.842 | 0.573 | 0.057 | 0.276 |
| 12 | Cascade | Global | 9 | 34.420 | 33.984 | 3.776 | 5.259 |
| 13 | Cascade | Local | 10 | 45.674 | 43.807 | 4.381 | 17.269 |
| 14 | Cascade | Regret | 13 | 2435.923 | 2435.250 | 187.327 | 717.466 |
| 15 | Cascade | Cascade | 5 | 0.333 | 0.166 | 0.033 | 0.068 |
