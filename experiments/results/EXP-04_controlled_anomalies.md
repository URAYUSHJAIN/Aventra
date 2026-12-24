# EXP-04_controlled_anomalies

Generated 2026-12-12T18:25:55Z by `py -3.12 -m ml.evaluation.controlled_report test` (seed 42, frozen settings sha256 `c0b6a39557f7a015`). Protocol: experiments/PROTOCOL.md §2.

Means over instruments with 95 % bootstrap intervals. Thresholds were set on clean validation days (2 % alarm budget) and applied unchanged to the test segment.

## Crypto (20 instruments)

Calibrated weights: statistical 0.3, fingerprint 0.0, isolation_forest 0.0, lof 0.7; fingerprint aggregation: mean.

| Detector | PR-AUC (single day) | ROC-AUC | Recall | Precision | F1 | Event recall (several days) | Chance | Delay (days) | False-alarm rate |
|---|---|---|---|---|---|---|---|---|---|
| statistical | 0.618 [0.567, 0.664] | 0.943 [0.936, 0.950] | 0.644 [0.603, 0.682] | 0.557 [0.502, 0.623] | 0.585 [0.552, 0.615] | 0.426 [0.386, 0.464] | 0.099 [0.079, 0.119] | 2.4 [1.9, 2.8] | 0.0210 [0.0168, 0.0250] |
| isolation_forest | 0.476 [0.406, 0.542] | 0.897 [0.889, 0.904] | 0.535 [0.438, 0.625] | 0.520 [0.426, 0.620] | 0.463 [0.372, 0.542] | 0.424 [0.338, 0.501] | 0.084 [0.061, 0.107] | 3.2 [3.0, 3.5] | 0.0245 [0.0166, 0.0334] |
| lof | 0.639 [0.556, 0.716] | 0.959 [0.949, 0.967] | 0.703 [0.585, 0.797] | 0.544 [0.448, 0.648] | 0.526 [0.451, 0.593] | 0.574 [0.474, 0.668] | 0.098 [0.067, 0.132] | 3.8 [3.5, 4.0] | 0.0365 [0.0230, 0.0516] |
| lstm_ae | 0.598 [0.519, 0.667] | 0.918 [0.911, 0.926] | 0.614 [0.531, 0.679] | 0.566 [0.477, 0.661] | 0.533 [0.460, 0.596] | 0.437 [0.384, 0.486] | 0.088 [0.063, 0.113] | 3.0 [2.7, 3.3] | 0.0252 [0.0168, 0.0338] |
| fingerprint | 0.523 [0.461, 0.578] | 0.896 [0.888, 0.905] | 0.574 [0.477, 0.641] | 0.502 [0.411, 0.603] | 0.460 [0.379, 0.528] | 0.510 [0.419, 0.588] | 0.107 [0.080, 0.135] | 2.0 [1.6, 2.4] | 0.0312 [0.0223, 0.0401] |
| ensemble_default | 0.585 [0.528, 0.639] | 0.930 [0.922, 0.937] | 0.626 [0.583, 0.655] | 0.534 [0.468, 0.604] | 0.563 [0.518, 0.603] | 0.464 [0.430, 0.497] | 0.090 [0.070, 0.109] | 2.6 [2.3, 3.0] | 0.0234 [0.0179, 0.0297] |
| ensemble_calibrated | 0.685 [0.614, 0.751] | 0.946 [0.939, 0.953] | 0.802 [0.762, 0.838] | 0.484 [0.417, 0.555] | 0.583 [0.532, 0.632] | 0.590 [0.515, 0.661] | 0.112 [0.087, 0.140] | 3.5 [3.3, 3.8] | 0.0398 [0.0286, 0.0535] |
| cusum_rolling_z | 0.103 [0.093, 0.114] | 0.764 [0.756, 0.773] | 0.104 [0.082, 0.128] | 0.135 [0.102, 0.177] | 0.103 [0.087, 0.118] | 0.682 [0.630, 0.728] | 0.110 [0.087, 0.134] | 2.4 [2.1, 2.6] | 0.0308 [0.0235, 0.0383] |
| escalation | 0.081 [0.074, 0.088] | 0.729 [0.719, 0.739] | 0.104 [0.077, 0.134] | 0.081 [0.067, 0.095] | 0.082 [0.067, 0.097] | 0.724 [0.648, 0.779] | 0.150 [0.117, 0.185] | 2.4 [2.2, 2.6] | 0.0471 [0.0319, 0.0675] |
| two_channel_rolling_z | n/a | n/a | 0.623 [0.531, 0.709] | 0.452 [0.386, 0.518] | 0.494 [0.431, 0.561] | 0.699 [0.642, 0.752] | 0.108 [0.085, 0.135] | 2.6 [2.5, 2.9] | 0.0341 [0.0239, 0.0464] |
| two_channel | n/a | n/a | 0.622 [0.530, 0.706] | 0.455 [0.379, 0.541] | 0.483 [0.427, 0.545] | 0.725 [0.661, 0.778] | 0.123 [0.094, 0.151] | 2.9 [2.7, 3.1] | 0.0356 [0.0255, 0.0478] |

Recall by anomaly type (validation thresholds):

| Detector | combined | price_jump_down | price_jump_up | range_spike | volume_spike | drift_down | drift_up | run_up_reversal | volatility_regime | volume_buildup |
|---|---|---|---|---|---|---|---|---|---|---|
| statistical | 0.85 | 0.91 | 0.92 | 0.39 | 0.16 | 0.18 | 0.22 | 0.86 | 0.74 | 0.12 |
| isolation_forest | 0.85 | 0.85 | 0.85 | 0.05 | 0.07 | 0.28 | 0.34 | 0.85 | 0.55 | 0.11 |
| lof | 0.85 | 0.94 | 0.78 | 0.45 | 0.49 | 0.53 | 0.41 | 0.94 | 0.57 | 0.41 |
| lstm_ae | 0.88 | 0.93 | 0.91 | 0.09 | 0.26 | 0.16 | 0.27 | 0.95 | 0.61 | 0.19 |
| fingerprint | 0.90 | 0.90 | 0.90 | 0.11 | 0.06 | 0.37 | 0.42 | 0.90 | 0.74 | 0.12 |
| ensemble_default | 0.94 | 0.97 | 0.97 | 0.16 | 0.08 | 0.21 | 0.27 | 0.98 | 0.73 | 0.13 |
| ensemble_calibrated | 0.97 | 0.99 | 0.96 | 0.55 | 0.53 | 0.49 | 0.37 | 1.00 | 0.68 | 0.41 |
| cusum_rolling_z | 0.16 | 0.16 | 0.12 | 0.04 | 0.04 | 0.90 | 0.80 | 0.91 | 0.60 | 0.22 |
| escalation | 0.16 | 0.15 | 0.10 | 0.04 | 0.06 | 0.93 | 0.93 | 0.93 | 0.67 | 0.16 |
| two_channel_rolling_z | 0.78 | 0.92 | 0.77 | 0.33 | 0.32 | 0.86 | 0.76 | 0.93 | 0.68 | 0.26 |
| two_channel | 0.78 | 0.93 | 0.76 | 0.32 | 0.32 | 0.92 | 0.89 | 0.93 | 0.65 | 0.24 |

Escalation channel: 2511 several-day anomalies detected; driving channel in the right signal group 0.82 [0.80, 0.85]; median start error -1.4 [-1.6, -1.1] days; start within two days 0.62 [0.59, 0.66].

Volatility of daily returns, test relative to validation segment: median ratio 0.82; higher in the test segment for 20% of the instruments.

## Forex (27 instruments)

Calibrated weights: statistical 0.2, fingerprint 0.1, isolation_forest 0.5, lof 0.2; fingerprint aggregation: max.

| Detector | PR-AUC (single day) | ROC-AUC | Recall | Precision | F1 | Event recall (several days) | Chance | Delay (days) | False-alarm rate |
|---|---|---|---|---|---|---|---|---|---|
| statistical | 0.928 [0.882, 0.966] | 0.994 [0.990, 0.998] | 0.942 [0.897, 0.978] | 0.620 [0.574, 0.668] | 0.736 [0.702, 0.773] | 0.675 [0.618, 0.730] | 0.111 [0.092, 0.130] | 2.2 [2.0, 2.4] | 0.0234 [0.0190, 0.0280] |
| isolation_forest | 0.915 [0.860, 0.961] | 0.995 [0.990, 0.998] | 0.983 [0.961, 0.999] | 0.593 [0.505, 0.677] | 0.713 [0.642, 0.783] | 0.798 [0.750, 0.840] | 0.121 [0.090, 0.154] | 2.5 [2.3, 2.7] | 0.0378 [0.0244, 0.0532] |
| lof | 0.802 [0.705, 0.888] | 0.951 [0.916, 0.979] | 0.903 [0.856, 0.945] | 0.435 [0.323, 0.552] | 0.519 [0.413, 0.624] | 0.680 [0.604, 0.753] | 0.238 [0.151, 0.339] | 3.3 [2.9, 3.7] | 0.1430 [0.0739, 0.2261] |
| lstm_ae | 0.965 [0.921, 0.992] | 0.998 [0.996, 1.000] | 0.990 [0.977, 0.998] | 0.584 [0.499, 0.671] | 0.705 [0.623, 0.779] | 0.788 [0.730, 0.843] | 0.151 [0.104, 0.210] | 2.4 [2.1, 2.8] | 0.0482 [0.0259, 0.0775] |
| fingerprint | 0.870 [0.795, 0.933] | 0.989 [0.980, 0.996] | 0.894 [0.814, 0.962] | 0.563 [0.451, 0.677] | 0.623 [0.532, 0.715] | 0.640 [0.554, 0.723] | 0.125 [0.074, 0.192] | 2.7 [2.4, 3.0] | 0.0583 [0.0326, 0.0875] |
| ensemble_default | 0.956 [0.917, 0.986] | 0.998 [0.995, 0.999] | 0.979 [0.951, 0.997] | 0.648 [0.579, 0.711] | 0.763 [0.704, 0.814] | 0.771 [0.707, 0.828] | 0.096 [0.076, 0.118] | 2.3 [2.1, 2.6] | 0.0263 [0.0171, 0.0384] |
| ensemble_calibrated | 0.965 [0.931, 0.990] | 0.998 [0.995, 0.999] | 0.988 [0.975, 0.998] | 0.579 [0.495, 0.661] | 0.704 [0.631, 0.773] | 0.791 [0.740, 0.837] | 0.134 [0.096, 0.180] | 2.5 [2.2, 2.8] | 0.0403 [0.0261, 0.0566] |
| cusum_rolling_z | 0.248 [0.216, 0.283] | 0.899 [0.889, 0.909] | 0.149 [0.119, 0.181] | 0.439 [0.311, 0.577] | 0.177 [0.149, 0.205] | 0.672 [0.629, 0.715] | 0.071 [0.047, 0.097] | 2.7 [2.6, 2.9] | 0.0173 [0.0113, 0.0236] |
| escalation | 0.189 [0.162, 0.220] | 0.870 [0.858, 0.882] | 0.116 [0.086, 0.150] | 0.331 [0.212, 0.461] | 0.126 [0.098, 0.153] | 0.761 [0.683, 0.827] | 0.070 [0.047, 0.094] | 2.9 [2.7, 3.0] | 0.0217 [0.0130, 0.0317] |
| two_channel_rolling_z | n/a | n/a | 0.969 [0.933, 0.995] | 0.639 [0.567, 0.715] | 0.754 [0.694, 0.813] | 0.816 [0.773, 0.855] | 0.099 [0.077, 0.121] | 2.6 [2.4, 2.8] | 0.0257 [0.0180, 0.0349] |
| two_channel | n/a | n/a | 0.969 [0.932, 0.995] | 0.660 [0.580, 0.742] | 0.765 [0.700, 0.828] | 0.819 [0.771, 0.864] | 0.088 [0.065, 0.112] | 2.8 [2.6, 3.0] | 0.0257 [0.0167, 0.0361] |

Recall by anomaly type (validation thresholds):

| Detector | price_jump_down | price_jump_up | drift_down | drift_up | run_up_reversal | volatility_regime |
|---|---|---|---|---|---|---|
| statistical | 0.94 | 0.95 | 0.54 | 0.51 | 0.92 | 0.73 |
| isolation_forest | 0.98 | 0.98 | 0.69 | 0.76 | 0.97 | 0.76 |
| lof | 0.87 | 0.94 | 0.54 | 0.60 | 0.94 | 0.64 |
| lstm_ae | 0.99 | 0.99 | 0.72 | 0.58 | 0.99 | 0.86 |
| fingerprint | 0.90 | 0.89 | 0.46 | 0.55 | 0.89 | 0.66 |
| ensemble_default | 0.98 | 0.98 | 0.64 | 0.70 | 0.96 | 0.78 |
| ensemble_calibrated | 0.99 | 0.99 | 0.67 | 0.73 | 0.99 | 0.78 |
| cusum_rolling_z | 0.15 | 0.14 | 0.74 | 0.68 | 0.84 | 0.44 |
| escalation | 0.11 | 0.13 | 0.81 | 0.83 | 0.85 | 0.56 |
| two_channel_rolling_z | 0.96 | 0.97 | 0.76 | 0.77 | 0.98 | 0.76 |
| two_channel | 0.97 | 0.97 | 0.76 | 0.79 | 0.98 | 0.75 |

Escalation channel: 2691 several-day anomalies detected; driving channel in the right signal group 0.86 [0.83, 0.89]; median start error -1.3 [-1.5, -1.0] days; start within two days 0.64 [0.61, 0.67].

Volatility of daily returns, test relative to validation segment: median ratio 0.99; higher in the test segment for 37% of the instruments.

## Mutual funds (30 instruments)

Calibrated weights: statistical 0.5, fingerprint 0.1, isolation_forest 0.2, lof 0.2; fingerprint aggregation: max.

| Detector | PR-AUC (single day) | ROC-AUC | Recall | Precision | F1 | Event recall (several days) | Chance | Delay (days) | False-alarm rate |
|---|---|---|---|---|---|---|---|---|---|
| statistical | 0.731 [0.669, 0.788] | 0.968 [0.958, 0.977] | 0.768 [0.703, 0.827] | 0.574 [0.533, 0.616] | 0.649 [0.603, 0.693] | 0.519 [0.471, 0.564] | 0.104 [0.090, 0.118] | 3.0 [2.7, 3.2] | 0.0217 [0.0184, 0.0255] |
| isolation_forest | 0.615 [0.538, 0.689] | 0.965 [0.954, 0.975] | 0.881 [0.775, 0.964] | 0.245 [0.190, 0.306] | 0.348 [0.284, 0.417] | 0.764 [0.669, 0.846] | 0.311 [0.241, 0.383] | 2.1 [1.8, 2.4] | 0.1634 [0.1151, 0.2205] |
| lof | 0.653 [0.542, 0.758] | 0.929 [0.888, 0.960] | 0.786 [0.670, 0.888] | 0.249 [0.184, 0.320] | 0.332 [0.262, 0.406] | 0.682 [0.581, 0.774] | 0.292 [0.222, 0.363] | 2.0 [1.7, 2.3] | 0.1511 [0.0998, 0.2086] |
| lstm_ae | 0.784 [0.686, 0.871] | 0.974 [0.958, 0.987] | 0.903 [0.812, 0.975] | 0.322 [0.253, 0.393] | 0.440 [0.364, 0.514] | 0.752 [0.667, 0.826] | 0.295 [0.226, 0.367] | 2.2 [1.9, 2.5] | 0.1223 [0.0773, 0.1766] |
| fingerprint | 0.378 [0.299, 0.467] | 0.915 [0.899, 0.931] | 0.532 [0.430, 0.638] | 0.305 [0.210, 0.411] | 0.304 [0.234, 0.379] | 0.435 [0.347, 0.530] | 0.140 [0.090, 0.203] | 2.9 [2.5, 3.2] | 0.0880 [0.0564, 0.1280] |
| ensemble_default | 0.784 [0.723, 0.841] | 0.980 [0.971, 0.987] | 0.914 [0.833, 0.971] | 0.330 [0.269, 0.397] | 0.452 [0.385, 0.524] | 0.711 [0.637, 0.779] | 0.237 [0.184, 0.296] | 2.4 [2.1, 2.7] | 0.1096 [0.0727, 0.1549] |
| ensemble_calibrated | 0.812 [0.746, 0.872] | 0.983 [0.975, 0.990] | 0.931 [0.869, 0.977] | 0.371 [0.301, 0.446] | 0.490 [0.417, 0.563] | 0.743 [0.681, 0.798] | 0.243 [0.187, 0.304] | 2.3 [2.0, 2.6] | 0.1114 [0.0683, 0.1671] |
| cusum_rolling_z | 0.179 [0.161, 0.199] | 0.858 [0.847, 0.868] | 0.199 [0.167, 0.235] | 0.173 [0.147, 0.202] | 0.169 [0.151, 0.187] | 0.596 [0.530, 0.661] | 0.161 [0.129, 0.194] | 2.6 [2.5, 2.8] | 0.0402 [0.0313, 0.0504] |
| escalation | 0.113 [0.104, 0.122] | 0.805 [0.787, 0.820] | 0.152 [0.113, 0.199] | 0.127 [0.086, 0.194] | 0.108 [0.091, 0.124] | 0.582 [0.493, 0.666] | 0.157 [0.124, 0.196] | 3.0 [2.8, 3.3] | 0.0515 [0.0392, 0.0660] |
| two_channel_rolling_z | n/a | n/a | 0.909 [0.841, 0.962] | 0.398 [0.340, 0.459] | 0.525 [0.458, 0.589] | 0.759 [0.700, 0.809] | 0.224 [0.173, 0.280] | 2.3 [2.0, 2.5] | 0.0850 [0.0508, 0.1298] |
| two_channel | n/a | n/a | 0.910 [0.838, 0.964] | 0.365 [0.313, 0.419] | 0.492 [0.435, 0.548] | 0.741 [0.676, 0.796] | 0.229 [0.178, 0.291] | 2.4 [2.1, 2.7] | 0.0926 [0.0574, 0.1385] |

Recall by anomaly type (validation thresholds):

| Detector | price_jump_down | price_jump_up | drift_down | drift_up | run_up_reversal | volatility_regime |
|---|---|---|---|---|---|---|
| statistical | 0.77 | 0.77 | 0.29 | 0.30 | 0.78 | 0.70 |
| isolation_forest | 0.91 | 0.85 | 0.69 | 0.66 | 0.86 | 0.84 |
| lof | 0.75 | 0.82 | 0.44 | 0.66 | 0.82 | 0.81 |
| lstm_ae | 0.92 | 0.89 | 0.63 | 0.59 | 0.92 | 0.87 |
| fingerprint | 0.58 | 0.49 | 0.34 | 0.23 | 0.61 | 0.55 |
| ensemble_default | 0.93 | 0.90 | 0.56 | 0.54 | 0.92 | 0.82 |
| ensemble_calibrated | 0.94 | 0.92 | 0.53 | 0.64 | 0.94 | 0.86 |
| cusum_rolling_z | 0.18 | 0.22 | 0.50 | 0.57 | 0.69 | 0.62 |
| escalation | 0.13 | 0.17 | 0.52 | 0.57 | 0.64 | 0.60 |
| two_channel_rolling_z | 0.92 | 0.90 | 0.58 | 0.66 | 0.93 | 0.87 |
| two_channel | 0.91 | 0.90 | 0.55 | 0.63 | 0.93 | 0.86 |

Escalation channel: 2318 several-day anomalies detected; driving channel in the right signal group 0.72 [0.66, 0.78]; median start error -2.3 [-3.1, -1.7] days; start within two days 0.55 [0.50, 0.60].

Volatility of daily returns, test relative to validation segment: median ratio 1.33; higher in the test segment for 90% of the instruments.

## Explanations (crypto, single-day anomalies)

Share of anomalies whose top-ranked dimension belongs to the changed signal group.

| Method | Overall | combined | price_jump_down | price_jump_up | range_spike | volume_spike |
|---|---|---|---|---|---|---|
| fingerprint | 0.837 [0.776, 0.888] | 0.86 | 0.85 | 0.83 | 0.93 | 0.71 |
| rolling_z | 0.800 [0.753, 0.837] | 0.79 | 0.73 | 0.68 | 0.89 | 0.92 |
| isolation_forest_occlusion | 0.631 [0.588, 0.676] | 0.81 | 0.12 | 0.44 | 0.86 | 0.92 |
| chance_fingerprint | 0.398 [0.392, 0.400] | 0.59 | 0.39 | 0.39 | 0.41 | 0.20 |
| chance_rolling_z | 0.447 [0.443, 0.450] | 0.75 | 0.49 | 0.49 | 0.25 | 0.25 |

Fingerprint against occlusion: mean difference +0.207, better on 19 of 20 instruments, p = 0.0001 (Wilcoxon).

## Tests: H1_single_day_pr_auc_calibrated_vs

| Class | Against | Mean difference | Better / worse on | p | p (Holm) |
|---|---|---|---|---|---|
| Crypto | statistical | +0.067 | 15 / 5 of 20 | 0.0042 | 0.021 |
| Crypto | isolation_forest | +0.209 | 20 / 0 of 20 | 1.9e-06 | 2.9e-05 |
| Crypto | lof | +0.046 | 14 / 6 of 20 | 0.0027 | 0.016 |
| Crypto | lstm_ae | +0.087 | 18 / 2 of 20 | 3.6e-05 | 0.0004 |
| Crypto | fingerprint | +0.163 | 19 / 1 of 20 | 3.8e-06 | 5.3e-05 |
| Crypto | ensemble_default | +0.100 | 19 / 1 of 20 | 1.9e-05 | 0.00023 |
| Forex | statistical | +0.037 | 21 / 1 of 27 | 4.6e-05 | 0.00042 |
| Forex | isolation_forest | +0.050 | 19 / 2 of 27 | 0.00012 | 0.00085 |
| Forex | lof | +0.163 | 23 / 2 of 27 | 3.6e-05 | 0.0004 |
| Forex | lstm_ae | +0.000 | 9 / 10 of 27 | 0.63 | 1 |
| Forex | fingerprint | +0.095 | 20 / 1 of 27 | 6.9e-05 | 0.00055 |
| Forex | ensemble_default | +0.009 | 9 / 7 of 27 | 0.41 | 1 |
| Mutual funds | statistical | +0.082 | 28 / 2 of 30 | 1.6e-07 | 2.8e-06 |
| Mutual funds | isolation_forest | +0.197 | 28 / 2 of 30 | 1e-06 | 1.6e-05 |
| Mutual funds | lof | +0.159 | 26 / 3 of 30 | 8e-06 | 0.0001 |
| Mutual funds | lstm_ae | +0.028 | 13 / 16 of 30 | 0.57 | 1 |
| Mutual funds | fingerprint | +0.434 | 29 / 1 of 30 | 3.7e-09 | 6.7e-08 |
| Mutual funds | ensemble_default | +0.028 | 20 / 9 of 30 | 0.035 | 0.14 |

## Tests: H2_several_days_recall_two_channel_vs

| Class | Against | Mean difference | Better / worse on | p | p (Holm) |
|---|---|---|---|---|---|
| Crypto | statistical | +0.299 | 19 / 1 of 20 | 3.8e-06 | 8.8e-05 |
| Crypto | isolation_forest | +0.301 | 19 / 1 of 20 | 3.8e-06 | 8.8e-05 |
| Crypto | lof | +0.151 | 17 / 3 of 20 | 0.00048 | 0.0077 |
| Crypto | lstm_ae | +0.288 | 20 / 0 of 20 | 1.9e-06 | 5e-05 |
| Crypto | fingerprint | +0.215 | 20 / 0 of 20 | 1.9e-06 | 5e-05 |
| Crypto | ensemble_default | +0.261 | 18 / 2 of 20 | 9.5e-06 | 0.00019 |
| Crypto | ensemble_calibrated | +0.135 | 18 / 2 of 20 | 0.0014 | 0.021 |
| Crypto | cusum_rolling_z | +0.043 | 11 / 9 of 20 | 0.12 | 1 |
| Crypto | two_channel_rolling_z | +0.027 | 10 / 9 of 20 | 0.28 | 1 |
| Forex | statistical | +0.144 | 23 / 2 of 27 | 3.6e-05 | 0.00065 |
| Forex | isolation_forest | +0.022 | 14 / 12 of 27 | 0.17 | 1 |
| Forex | lof | +0.139 | 20 / 7 of 27 | 0.0019 | 0.026 |
| Forex | lstm_ae | +0.031 | 17 / 9 of 27 | 0.17 | 1 |
| Forex | fingerprint | +0.179 | 24 / 1 of 27 | 1.4e-05 | 0.00026 |
| Forex | ensemble_default | +0.048 | 19 / 6 of 27 | 0.0074 | 0.096 |
| Forex | ensemble_calibrated | +0.029 | 16 / 10 of 27 | 0.073 | 0.81 |
| Forex | cusum_rolling_z | +0.147 | 24 / 3 of 27 | 3.1e-06 | 7.4e-05 |
| Forex | two_channel_rolling_z | +0.004 | 14 / 11 of 27 | 0.88 | 1 |
| Mutual funds | statistical | +0.221 | 28 / 2 of 30 | 3.1e-07 | 8.5e-06 |
| Mutual funds | isolation_forest | -0.024 | 7 / 23 of 30 | 0.077 | 0.81 |
| Mutual funds | lof | +0.058 | 16 / 13 of 30 | 0.17 | 1 |
| Mutual funds | lstm_ae | -0.011 | 12 / 16 of 30 | 0.45 | 1 |
| Mutual funds | fingerprint | +0.305 | 28 / 1 of 30 | 4.3e-06 | 9.1e-05 |
| Mutual funds | ensemble_default | +0.029 | 19 / 11 of 30 | 0.052 | 0.63 |
| Mutual funds | ensemble_calibrated | -0.003 | 12 / 17 of 30 | 0.75 | 1 |
| Mutual funds | cusum_rolling_z | +0.145 | 26 / 4 of 30 | 6.3e-05 | 0.0011 |
| Mutual funds | two_channel_rolling_z | -0.019 | 8 / 18 of 30 | 0.13 | 1 |

## Tests: cost_single_day_recall_two_channel_vs

| Class | Against | Mean difference | Better / worse on | p | p (Holm) |
|---|---|---|---|---|---|
| Crypto | ensemble_calibrated | -0.180 | 0 / 20 of 20 | 1.9e-06 | 5.7e-06 |
| Forex | ensemble_calibrated | -0.019 | 0 / 7 of 27 | 0.018 | 0.018 |
| Mutual funds | ensemble_calibrated | -0.022 | 5 / 18 of 30 | 0.0026 | 0.0053 |

## Limitations

- Inserted anomalies are design choices; the results do not measure detection of real events (see EXP-05).
- Real series contain genuine unusual days that count as false alarms, so false-alarm rates are upper bounds.
- Only instruments that exist today with a complete five-year history are included (survivorship bias).
- The design was informed by EXP-03, which used some of the same assets on another venue.
- Precision and F1 are stated for 10 anomalies per 274 normal days and change with the base rate.
