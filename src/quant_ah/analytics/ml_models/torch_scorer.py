from __future__ import annotations

import numpy as np
import pandas as pd
import torch


class TorchTemporalScorer:
    """Lightweight deterministic temporal feature conv/attention scorer powered by Conda `d2l` PyTorch."""

    def __init__(self) -> None:
        self.device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
        # Fixed temporal momentum & volatility-adjusted Sharpe kernel (no random initialization drift)
        self.kernel = torch.tensor(
            [[[-0.08, -0.04, 0.02, 0.08, 0.14, 0.22, 0.30, 0.36]]],
            dtype=torch.float32,
            device=self.device,
        )

    def score_bonus(self, df: pd.DataFrame) -> float:
        """Computes a [-6.0, +6.0] risk-adjusted temporal pattern bonus from recent 20 bars."""
        if len(df) < 12:
            return 0.0
        closes = df["close"].astype(float).tail(12).to_numpy()
        rets = np.diff(closes) / np.maximum(closes[:-1], 1e-4)
        vol = float(np.std(rets)) + 1e-4
        norm_rets = np.clip(rets / vol, -3.0, 3.0)

        with torch.no_grad():
            x = torch.tensor(norm_rets, dtype=torch.float32, device=self.device).view(1, 1, -1)
            conv_out = torch.nn.functional.conv1d(x, self.kernel)
            activated = torch.tanh(conv_out.mean()).item()
        return round(float(activated * 6.0), 2)
